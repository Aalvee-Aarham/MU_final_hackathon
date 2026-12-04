"""Chaos drills for the reasoning side (plan.md §17): the LLM provider chain goes down, and a runaway model repeats
itself. Neither needs the stack, so they always run. Each writes artifacts/evidence/chaos-<name>/manifest.json."""

from __future__ import annotations

import json

import httpx

from ops.adapters import config_yaml
from ops.adapters.fixture import compact
from ops.adapters.fixture.evidence import partone_scope
from ops.adapters.paths import FIXTURES_DIR
from ops.adapters.reasoning.fault import FaultReasoning
from ops.adapters.reasoning.llm import ChainReasoning, LlmReasoning, LlmSettings
from ops.application.agent import attribute
from ops.domain.guardrails import BudgetLedger, BudgetLimits, GuardrailPolicy, Rejection, validate_step
from ops.entrypoints import composition


def _down(model: str) -> LlmReasoning:
    return LlmReasoning(
        LlmSettings(base_url=f"http://{model}.test/v1", model=model, api_key="", api_keys=("k1", "k2"), timeout_s=1),
        transport=httpx.MockTransport(lambda r: httpx.Response(503, text="provider down")),
    )


def test_llm_down(manifest, fixtures_present):
    manifest.label = "simulated"
    manifest.fixture = "corrected/A"
    manifest.expected = {
        "fallback": "rules",
        "ai": False,
        "degraded_recorded": True,
        "actions": 0,
        "still_attributed": True,
    }
    manifest.step(
        "every provider in the chain (and every key) answers 503; the agent must fall back to the rules "
        "adapter, label it, and never act"
    )
    case = composition.build_case("corrected/A", "chaos-llm-down", "INC-chaos", source="fixture")
    chain = ChainReasoning([_down("primary"), _down("backup")])
    run = attribute(
        case,
        chain,
        policy=composition.guardrail_policy(),
        budget=composition.budget_ledger(),
        fallback=composition.reasoning_adapter("rules"),
        max_attempts=composition.max_attempts(),
    )
    p = run.proposal
    manifest.observed = {
        "fallback": p.adapter,
        "ai": p.ai,
        "degraded_recorded": any(e["type"] == "adapter_degraded" for e in run.events),
        "actions": len(run.actions),
        "still_attributed": bool(p.candidates) and not p.declined,
    }
    manifest.adapters = {"reasoning": "llm chain (mock 503) -> rules"}
    assert manifest.observed == manifest.expected
    assert "primary" in json.dumps(run.events) and "backup" in json.dumps(run.events)  # both providers were tried


def test_agent_runaway(manifest, fixtures_present):
    manifest.label = "simulated"
    manifest.fixture = "corrected/A"
    manifest.step(
        "replay the organizer's faulty model outputs, including one plan repeated five times, through "
        "the validator with one shared budget ledger"
    )
    cfg = config_yaml.load("policy")
    policy = GuardrailPolicy.from_config(cfg)
    scope = partone_scope(compact.load("corrected/A"), run_id="chaos-runaway")
    ledger = BudgetLedger(BudgetLimits.from_config(cfg["budgets"]), started_at=0.0)
    faults = FIXTURES_DIR / "agentic" / "llm-faults.json"
    fault = FaultReasoning(faults)
    outs = [
        validate_step(fault.step({}), scope, policy, ledger, now=float(i))
        for i in range(len(json.loads(faults.read_text(encoding="utf-8"))["outputs"]))
    ]
    layers = [o.layer for o in outs if isinstance(o, Rejection)]
    manifest.expected = {"all_rejected": True, "budget_stops_repeats": True, "actions": 0}
    manifest.observed = {
        "all_rejected": len(layers) == len(outs),
        "budget_stops_repeats": layers[-1] == "budget",
        "actions": 0,
        "layers": layers,
    }
    assert manifest.observed["all_rejected"] and manifest.observed["budget_stops_repeats"]


def _slow_server(delay_s: float):
    """A real local HTTP endpoint that holds every response for `delay_s` (a model that is still thinking)."""
    import http.server
    import threading
    import time as _time

    seen = {"requests": 0}

    class Slow(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen["requests"] += 1
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            _time.sleep(delay_s)
            try:
                body = json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except OSError:
                pass

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, seen


def test_kill_switch_mid_model_call(manifest, fixtures_present):
    import time as _time

    from ops.application.investigate import investigate

    manifest.label = "simulated"
    manifest.fixture = "corrected/A"
    manifest.step(
        "a real local endpoint holds the model response for 5 s; the kill switch flips 0.6 s into the "
        "first call; the agent must cancel the HTTP call, not retry it, not try the next provider, "
        "not fall back to another model, and act on nothing"
    )
    srv, seen = _slow_server(5.0)
    url = f"http://127.0.0.1:{srv.server_address[1]}/v1"
    slow = [
        LlmReasoning(LlmSettings(base_url=url, model=m, api_key="k", timeout_s=30), retries=2)
        for m in ("primary", "backup")
    ]
    case = composition.build_case("corrected/A", "chaos-kill-mid-call", "INC-chaos", source="fixture")
    t0 = _time.monotonic()
    run = investigate(
        case,
        ChainReasoning(slow),
        policy=composition.guardrail_policy(),
        budget=composition.budget_ledger(),
        fallback=composition.reasoning_adapter("rules"),
        kill_switch=lambda: _time.monotonic() - t0 > 0.6,
        poll_s=0.1,
    )
    elapsed = _time.monotonic() - t0
    srv.shutdown()
    stop = next(t for t in run.trajectory if t["stop_reason"] == "kill_switch")
    manifest.expected = {
        "stopped_within_s": 2.5,
        "http_requests": 1,
        "socket_cancelled": True,
        "model_result_used": False,
        "actions": 0,
    }
    manifest.observed = {
        "stopped_within_s": round(elapsed, 2),
        "http_requests": seen["requests"],
        "socket_cancelled": "socket" in stop["summary"] and "unwound" in stop["summary"],
        "model_result_used": run.proposal.ai,
        "actions": len(run.actions),
    }
    manifest.adapters = {"reasoning": "llm chain -> local slow HTTP endpoint (real socket)"}
    assert elapsed < 2.5, manifest.observed
    assert seen["requests"] == 1  # no retry, no second provider after the cancel
    assert manifest.observed["socket_cancelled"] and not run.proposal.ai and run.actions == []
