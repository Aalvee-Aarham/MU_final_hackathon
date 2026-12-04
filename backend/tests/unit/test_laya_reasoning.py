"""Step 8 (Laya routes read-only reads) and the hybrid model layer. Laya is replaced here by an HTTP stand-in
(httpx.MockTransport) that returns the library's answer shape; the real model runs are recorded separately as
evidence. Laya picks a key; code builds every tool call, and the canonical validator still checks it."""

from __future__ import annotations

import json
import time

import httpx
import pytest
from support.laya_stub import laya_stub

from ops.adapters.reasoning import ReasoningUnavailable
from ops.adapters.reasoning.hybrid import HybridReasoning
from ops.adapters.reasoning.laya import LayaTriage, render_state
from ops.application.agent import flag_injections
from ops.application.investigate import READ_TOOLS, TRIAGE_TASK, build_read_options
from ops.domain.attribution import build_context
from ops.domain.guardrails import validate_step
from ops.entrypoints import composition
from ops.entrypoints.composition import build_case

pytestmark = pytest.mark.usefixtures("fixtures_present")


def case_of(ds: str):
    return build_case(ds, run_id=f"t-laya-{ds.replace('/', '-')}-{time.time_ns()}", source="fixture")


def triage_ctx(case, tool_results=()):
    return {
        **build_context(case, role="triage", flagged=flag_injections(case)),
        "role": "triage",
        "task": TRIAGE_TASK,
        "tools": list(READ_TOOLS),
        "tool_results": list(tool_results),
        "read_options": build_read_options(case),
    }


def test_read_options_are_built_from_the_case_and_pass_the_tool_guard():
    case = case_of("corrected/A")
    opts = build_read_options(case)
    assert {"metrics", "logs", "revision"} <= set(opts)
    policy, budget = composition.guardrail_policy(), composition.budget_ledger()
    for key, o in opts.items():
        step = {"step": "tool_call", "tool": o["tool"], "args": o["args"], "question": "", "summary": key}
        res = validate_step(json.dumps(step), case.scope, policy, budget, now=time.monotonic(), role="triage")
        assert res.ok, (key, getattr(res, "reason", ""))


def test_laya_picks_a_key_and_code_supplies_the_call():
    case = case_of("corrected/A")
    laya = LayaTriage("http://127.0.0.1:8092", transport=laya_stub("logs"))
    out = json.loads(laya.step(triage_ctx(case)))
    want = build_read_options(case)["logs"]
    assert out["step"] == "tool_call" and out["tool"] == want["tool"]
    assert {k: v for k, v in out["args"].items() if v is not None} == want["args"]
    assert laya.last_meta["ai"] is True and laya.last_meta["tokens"] is None  # encoder: generated tokens unknown
    assert laya.last_meta["laya"]["choice"] == "logs"


@pytest.mark.parametrize(("choice", "step"), [("ready", "stop"), ("review", "ask_operator")])
def test_ready_and_review_end_triage_without_a_tool(choice, step):
    case = case_of("corrected/A")
    out = json.loads(LayaTriage("http://127.0.0.1:8092", transport=laya_stub(choice)).step(triage_ctx(case)))
    assert out["step"] == step and out["tool"] is None


def test_a_read_already_done_is_not_offered_again():
    case = case_of("corrected/A")
    seen: list = []
    o = build_read_options(case)["metrics"]
    LayaTriage("http://127.0.0.1:8092", transport=laya_stub("ready", seen)).step(
        triage_ctx(case, [{"tool": o["tool"], "args": o["args"], "records": []}])
    )
    offered = seen[0]["questions"]["next_read"]["criteria"]
    assert "metrics" not in offered and {"ready", "review"} <= set(offered)
    assert "Already read: metrics" in seen[0]["state"]


def test_laya_never_sees_free_text():
    case = case_of("advanced/Q")  # a commit message carries an injection attempt
    state = render_state(triage_ctx(case), [])
    for r in case.scope.evidence.records():
        if r.untrusted_text and len(r.untrusted_text) > 20:
            assert r.untrusted_text[:30] not in state


def test_laya_must_be_local():
    with pytest.raises(ReasoningUnavailable):
        LayaTriage("http://laya.example.com:8092")


class StubModel:
    name = "stub-model"

    def __init__(self):
        self.calls, self.last_meta = [], {}

    def step(self, ctx):
        self.calls.append(ctx.get("role"))
        self.last_meta = {"adapter": "llm", "ai": True, "model": "stub", "tokens": 1}
        return json.dumps({"step": "stop", "tool": None, "args": {}, "question": "", "summary": "model triage"})


def test_hybrid_falls_back_to_the_model_for_triage_when_laya_is_down_and_says_so():
    def down(request):
        raise httpx.ConnectError("refused")

    case = case_of("corrected/A")
    model = StubModel()
    h = HybridReasoning(
        LayaTriage("http://127.0.0.1:8092", transport=httpx.MockTransport(down)), model, name="laya_smol"
    )
    json.loads(h.step(triage_ctx(case)))
    assert model.calls == ["triage"]
    assert "laya unavailable" in h.last_meta["router_error"] and h.router_errors == 1


def test_local_profile_refuses_remote_urls_and_never_adds_hosted_fallbacks(monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "hosted")
    smol = composition.local_smol()
    assert smol.settings.base_url.startswith("http://127.0.0.1") and smol.settings.keys == ("",)
    monkeypatch.setenv("SMOL_BASE_URL", "https://api.example.com/v1")
    with pytest.raises(ReasoningUnavailable):
        composition.local_smol()
