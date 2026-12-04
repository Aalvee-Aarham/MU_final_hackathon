"""R15 bounded multi-step agent (issue #5 task 2): triage with allowlisted read-only tools -> attributor -> verifier.
Every step goes through the five guardrail layers and is recorded as `agent_step`; the agent only proposes; budgets
and the kill switch stop it. The model here is scripted so each path is exercised deterministically; the real model
runs through the same loop (CLI `investigate`, the worker pipeline)."""

from __future__ import annotations

import json
import time

import pytest

from ops.application.investigate import EvidenceTools, investigate
from ops.domain.guardrails import BudgetLedger, BudgetLimits
from ops.entrypoints import composition

pytestmark = pytest.mark.usefixtures("fixtures_present")
WINDOW = ("2026-12-03T02:00:00+06:00", "2026-12-03T02:05:00+06:00")


class Script:
    """A stand-in model answering per role from a queue; records every context it saw."""

    name = "scripted"

    def __init__(self, **per_role):
        self.per_role = {k: list(v) for k, v in per_role.items()}
        self.contexts: list[dict] = []
        self.last_meta = {"adapter": "scripted", "ai": True, "tokens": 10}

    def step(self, context):
        self.contexts.append(context)
        queue = self.per_role.get(context["role"]) or []
        out = queue.pop(0) if len(queue) > 1 else (queue[0] if queue else stop(context["role"], "done"))
        return out if isinstance(out, str) else json.dumps(out)


def stop(role="triage", summary="enough"):
    return (
        {"step": "stop", "tool": None, "args": {}, "question": "", "summary": summary}
        if role == "triage"
        else {"step": "stop", "claims": [], "question": "", "summary": summary}
    )


def tool(name, **args):
    return {"step": "tool_call", "tool": name, "args": args, "question": "", "summary": f"read {name}"}


def attribution(ref_alias="C2"):
    return {
        "step": "propose_attribution",
        "ranking": [
            {"candidate_id": ref_alias, "mechanism": "http1_pool_overflow", "supporting": ["E3"], "contradicting": []}
        ],
        "intent": "mistake",
        "claims": [],
        "question": "",
        "summary": "pool cut",
        "injection": [],
    }


def case_A():
    return composition.build_case("corrected/A", f"R-loop-{time.time_ns()}", "INC-loop", source="fixture")


def run(model, *, case=None, limits=None, kill=lambda: False, **kw):
    case = case or case_A()
    budget = BudgetLedger(limits, started_at=time.monotonic()) if limits else composition.budget_ledger()
    return case, investigate(
        case,
        model,
        policy=composition.guardrail_policy(),
        budget=budget,
        fallback=composition.reasoning_adapter("rules"),
        kill_switch=kill,
        **kw,
    )


def test_triage_reads_with_tools_then_the_attributor_proposes_and_the_verifier_checks():
    model = Script(
        triage=[
            tool("query_logs", selector='{service_name="payments-api"}', start=WINDOW[0], end=WINDOW[1], limit=5),
            stop(),
        ],
        attributor=[attribution()],
        verifier=[stop("verifier", "C1 ruled out by direction")],
    )
    _case, r = run(model)
    roles = [t["role"] for t in r.trajectory]
    assert roles == ["triage", "triage", "attributor", "verifier"]
    assert r.trajectory[0]["tool"] == "query_logs" and r.trajectory[0]["result_ref"]
    seen = model.contexts[2]["tool_results"]  # the attributor sees what triage read
    assert seen and seen[0]["tool"] == "query_logs" and seen[0]["records"]
    assert all(rec["alias"].startswith("E") for rec in seen[0]["records"])
    assert r.proposal.candidates[0]["change_ref"] == "a41f9c2" and r.proposal.ai
    assert [e["type"] for e in r.events].count("agent_step") == 4
    assert r.actions == []


def test_tool_results_never_echo_untrusted_text_into_trusted_context():
    tools = EvidenceTools(case_A())
    out = tools.run("query_logs", {"selector": "{}", "start": WINDOW[0], "end": WINDOW[1], "limit": 20})
    assert out["records"] and all("untrusted block" in r["summary"] or r["signal"] != "log" for r in out["records"])


def test_a_write_tool_is_a_human_checkpoint_and_is_never_executed():
    write = tool("open_revert_pr", target="DestinationRule/ledger-service", dry_run=True, idempotency_key="k-1")
    model = Script(triage=[write], attributor=[attribution()])
    _case, r = run(model)
    assert r.actions == []
    step = r.trajectory[0]
    assert step["stop_reason"] == "human_checkpoint" and step["tool"] == "open_revert_pr"
    assert any(e["type"] == "agent_step" and e.get("stop_reason") == "human_checkpoint" for e in r.events)
    assert r.proposal.candidates  # attribution still proposed; a human decides any write


def test_the_agent_cannot_confirm_approve_or_close():
    model = Script(
        triage=[{"step": "stop", "summary": "x", "status": "RESOLVED", "close_incident": True}],
        attributor=[attribution()],
    )
    _case, r = run(model)
    rej = [e for e in r.events if e["type"] == "guard_rejected"]
    assert rej and rej[0]["layer"] == "policy"
    assert r.actions == [] and r.proposal.status == "proposed"


def test_step_budget_stops_the_loop_and_escalates_with_the_trajectory():
    loop = tool("query_metrics", selector="http_requests_total", start=WINDOW[0], end=WINDOW[1])
    model = Script(triage=[loop, tool("query_logs", selector="{}", start=WINDOW[0], end=WINDOW[1])] * 10)
    limits = BudgetLimits(
        max_agent_steps=3, max_tool_calls=30, max_tokens=60000, max_wall_clock_seconds=300, max_identical_plans=2
    )
    _case, r = run(model, limits=limits)
    assert any(e["type"] == "agent_budget_exceeded" for e in r.events)
    assert len([t for t in r.trajectory if t["adapter"] == "scripted"]) <= 3
    assert r.proposal.adapter in ("rules", "analyzer") and r.proposal.ai is False  # labelled, not the AI result
    assert r.trajectory  # escalation carries the trajectory


def test_repeating_the_same_tool_call_ends_triage_without_reading_twice():
    same = tool("query_metrics", selector="http_requests_total", start=WINDOW[0], end=WINDOW[1])
    model = Script(triage=[same, same, same], attributor=[attribution()])
    _case, r = run(model)
    tri = [t for t in r.trajectory if t["role"] == "triage"]
    assert len(tri) == 2 and tri[1]["stop_reason"] == "repeated_tool_call"


def test_kill_switch_between_steps_stops_before_the_next_model_call():
    flips = iter([False, True])
    model = Script(
        triage=[
            tool("query_logs", selector="{}", start=WINDOW[0], end=WINDOW[1]),
            tool("get_trace", trace_id="tr-a01"),
        ],
        attributor=[attribution()],
    )
    _case, r = run(model, kill=lambda: next(flips, True))
    assert len(model.contexts) == 1  # the second step was never sent to the model
    assert r.trajectory[-1]["stop_reason"] == "kill_switch"
    assert r.proposal.ai is False and r.actions == []


def test_rules_adapter_runs_the_same_loop_without_tools():
    _case, r = run(composition.reasoning_adapter("rules"))
    assert r.proposal.candidates[0]["change_ref"] == "a41f9c2"
    assert all(t["stop_reason"] != "kill_switch" for t in r.trajectory)
