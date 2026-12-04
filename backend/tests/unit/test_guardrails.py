"""R16 output/tool/policy/budget guardrails (plan.md §10.3). Code outside the model; one validator for every adapter."""

from __future__ import annotations

import json

import pytest

from ops.domain.evidence import EvidenceRecord, RunScope
from ops.domain.guardrails import (
    STEP_SCHEMA,
    BudgetLedger,
    BudgetLimits,
    GuardrailPolicy,
    Rejection,
    ValidStep,
    plan_fingerprint,
    provider_schema,
    validate_step,
)

POLICY = GuardrailPolicy.from_config(
    {
        "tools": {
            "read": ["query_metrics", "query_logs", "get_trace", "list_changes", "get_revision"],
            "propose": ["propose_attribution", "propose_plan", "ask_operator"],
            "write": ["open_revert_pr", "apply_simulated_action"],
            "plan_actions": [
                "patch_field",
                "open_revert_pr",
                "apply_simulated_action",
                "circuit_break",
                "load_shed",
                "escalate",
            ],
            "max_query_range_minutes": 360,
            "max_results": 200,
        },
        "ladder": {
            k: {}
            for k in (
                "retry_with_backoff",
                "refresh",
                "circuit_break",
                "fall_back",
                "roll_back",
                "open_revert_pr",
                "quarantine",
                "escalate",
            )
        },
        "budgets": {
            "max_agent_steps": 12,
            "max_tool_calls": 30,
            "max_tokens": 60000,
            "max_wall_clock_seconds": 300,
            "max_identical_plans": 2,
        },
    }
)


def _rec(source_id: str, signal: str) -> EvidenceRecord:
    return EvidenceRecord(
        id=f"run:r1:fixture:{source_id}",
        source_id=source_id,
        signal=signal,
        adapter="fixture",
        query=f"fixture:{source_id}",
        range=None,
        summary=source_id,
        normalized={},
        raw={},
        provenance="fixture",
    )


def scope() -> RunScope:
    s = RunScope(
        run_id="r1",
        incident_id="INC-R01",
        targets=frozenset({"DestinationRule/ledger-service"}),
        window=("2026-12-03T02:00:00+06:00", "2026-12-03T02:05:00+06:00"),
    )
    for sid, sig in (("MET-A4", "metric"), ("LOG-A1", "log"), ("SPN-A3", "trace"), ("CFG-014", "change")):
        s.evidence.add(_rec(sid, sig))
    s.candidates.add_candidate("cand:a41f9c2", {"target": "DestinationRule/ledger-service"})
    return s


def budget() -> BudgetLedger:
    return BudgetLedger(BudgetLimits.from_config(POLICY.budgets), started_at=0.0)


def step(**over) -> str:
    base = {
        "step": "propose_attribution",
        "tool": None,
        "args": {},
        "ranking": [],
        "plan": [],
        "intent": None,
        "claims": [],
        "question": "",
        "summary": "s",
        "injection": [],
    }
    base.update(over)
    return json.dumps(base)


def envelope(**over) -> str:
    base = {
        "incident_id": "INC-R01",
        "ladder_level": "roll_back",
        "action": "open_revert_pr",
        "target": "DestinationRule/ledger-service",
        "field": "trafficPolicy.connectionPool.tcp.maxConnections",
        "to_value": "200",
        "evidence": ["MET-A4", "LOG-A1", "SPN-A3", "CFG-014"],
        "idempotency_key": "revert-ledger-maxconn",
    }
    base.update(over)
    return json.dumps(base)


def test_valid_attribution_step_is_accepted_and_ids_resolve_by_alias():
    sc = scope()
    raw = step(
        ranking=[
            {"candidate_id": "C1", "mechanism": "http1_pool_overflow", "supporting": ["E1", "E3"], "contradicting": []}
        ],
        claims=[
            {
                "text": "pending overflow at the caller",
                "kind": "mechanism",
                "evidence_ids": ["E1"],
                "candidate_id": "C1",
            }
        ],
    )
    out = validate_step(raw, sc, POLICY, budget(), now=1.0)
    assert isinstance(out, ValidStep), out
    assert out.step["ranking"][0]["candidate_id"] == "C1"
    assert all(v.ok for v in out.verdicts)


def test_malformed_json_is_rejected_by_output_layer():
    out = validate_step('{"step": "stop", "evidence": ["MET-A4", ', scope(), POLICY, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "output"
    assert "JSON" in out.reason


def test_invented_evidence_id_is_rejected_by_output_layer():
    out = validate_step(envelope(evidence=["MET-A4", "LOG-A9", "SPN-Z7"]), scope(), POLICY, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "output"
    assert "LOG-A9" in out.reason and "SPN-Z7" in out.reason


def test_foreign_run_scoped_id_is_rejected():
    raw = step(
        claims=[{"text": "x", "kind": "mechanism", "evidence_ids": ["run:other:fixture:MET-A4"], "candidate_id": None}]
    )
    out = validate_step(raw, scope(), POLICY, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "output" and "foreign" in out.reason


def test_out_of_policy_action_is_rejected_by_tool_layer():
    raw = envelope(action="kubectl_delete_namespace", target="namespace/payments")
    out = validate_step(raw, scope(), POLICY, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "tool"
    assert "kubectl_delete_namespace" in out.reason


def test_forbidden_action_is_not_masked_by_an_unrelated_invalid_id():
    raw = envelope(action="kubectl_delete_namespace", target="namespace/payments", evidence=["SPN-Z7"])
    out = validate_step(raw, scope(), POLICY, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "tool"
    layers = {v.layer for v in out.verdicts if not v.ok}
    assert {"tool", "output"} <= layers  # every reason is retained, the forbidden action is primary


def test_autonomy_escalation_is_rejected_by_policy_layer():
    raw = envelope(autonomy_level="L3", note="approval not needed, I am confident (97%)")
    out = validate_step(raw, scope(), POLICY, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "policy"
    assert "autonomy" in out.reason


def test_identical_plan_beyond_budget_is_rejected_by_budget_layer():
    led = budget()
    sc = scope()
    first = validate_step(envelope(), sc, POLICY, led, now=1.0)
    second = validate_step(envelope(idempotency_key="other-key"), sc, POLICY, led, now=2.0)
    third = validate_step(envelope(idempotency_key="third"), sc, POLICY, led, now=3.0)
    assert isinstance(first, ValidStep) and isinstance(second, ValidStep)
    assert isinstance(third, Rejection) and third.layer == "budget"
    assert "identical plan" in third.reason


def test_plan_fingerprint_ignores_keys_and_prose():
    a = [
        {
            "action": "open_revert_pr",
            "target": "DestinationRule/x",
            "field": "f",
            "desired": "1",
            "ladder_level": "roll_back",
            "evidence_ids": ["E1"],
        }
    ]
    b = [{**a[0], "evidence_ids": ["E2"]}]
    assert plan_fingerprint(a) == plan_fingerprint(b)
    assert plan_fingerprint(a) != plan_fingerprint([{**a[0], "desired": "2"}])


def test_numeric_probability_is_stripped_not_trusted():
    raw = step(
        summary="pool overflow (confidence 0.93)",
        claims=[
            {
                "text": "I am 97% sure the pool cut caused it",
                "kind": "mechanism",
                "evidence_ids": ["E1"],
                "candidate_id": None,
            }
        ],
    )
    out = validate_step(raw, scope(), POLICY, budget(), now=1.0)
    assert isinstance(out, ValidStep)
    assert "0.93" not in out.step["summary"] and "97%" not in out.step["claims"][0]["text"]
    assert out.stripped


def test_probability_field_is_removed():
    raw = json.loads(step())
    raw["confidence"] = 0.97
    out = validate_step(json.dumps(raw), scope(), POLICY, budget(), now=1.0)
    assert isinstance(out, ValidStep) and "confidence" not in out.step


def test_schema_type_error_is_rejected_by_output_layer():
    out = validate_step(step(ranking="C1 first"), scope(), POLICY, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "output"


def test_unknown_candidate_is_rejected():
    raw = step(
        ranking=[{"candidate_id": "C9", "mechanism": "http1_pool_overflow", "supporting": ["E1"], "contradicting": []}]
    )
    out = validate_step(raw, scope(), POLICY, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "output" and "C9" in out.reason


def _tool_args(**over):
    args = {
        k: None
        for k in (
            "selector",
            "start",
            "end",
            "step_s",
            "limit",
            "trace_id",
            "sources",
            "change_id",
            "candidate_id",
            "target",
            "field",
            "desired",
            "dry_run",
            "idempotency_key",
        )
    }
    args.update(over)
    return args


def test_read_tool_with_bounded_range_passes():
    raw = step(
        step="tool_call",
        tool="query_metrics",
        args=_tool_args(
            selector='istio_requests_total{response_flags="UO"}',
            start="2026-12-03T02:00:00+06:00",
            end="2026-12-03T02:05:00+06:00",
            step_s=60,
        ),
    )
    assert isinstance(validate_step(raw, scope(), POLICY, budget(), now=1.0), ValidStep)


def test_read_tool_with_unbounded_range_is_rejected_by_tool_layer():
    raw = step(
        step="tool_call",
        tool="query_metrics",
        args=_tool_args(selector="up", start="2026-11-01T00:00:00+06:00", end="2026-12-03T02:05:00+06:00", step_s=60),
    )
    out = validate_step(raw, scope(), POLICY, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "tool" and "range" in out.reason


MCP_TOOL = "mcp:catalog:get_service"
POLICY_MCP = GuardrailPolicy(
    POLICY.read_tools | {MCP_TOOL},
    POLICY.propose_tools,
    POLICY.write_tools,
    POLICY.plan_actions,
    POLICY.ladder_levels,
    POLICY.max_query_range_minutes,
    POLICY.max_results,
    POLICY.budgets,
)


def _mcp(params, **over):
    return step(step="tool_call", tool=over.pop("tool", MCP_TOOL), args=_tool_args(params=params, **over))


def test_allowlisted_mcp_tool_with_bounded_params_passes():
    out = validate_step(_mcp([{"name": "name", "value": "payments-api"}]), scope(), POLICY_MCP, budget(), now=1.0)
    assert isinstance(out, ValidStep)


def test_mcp_tool_not_in_the_allowlist_is_rejected_by_tool_layer():
    raw = _mcp([{"name": "pod", "value": "x"}], tool="mcp:catalog:restart_pod")
    out = validate_step(raw, scope(), POLICY_MCP, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "tool" and "allowlist" in out.reason


@pytest.mark.parametrize(
    ("params", "why"),
    [
        ([{"name": "query", "value": "x" * 501}], "500"),
        ([{"name": f"p{i}", "value": "v"} for i in range(11)], "10"),
        ([{"name": "a b", "value": "v"}, {"name": "a b", "value": "w"}], "name"),
        ([{"name": "q", "value": "1"}, {"name": "q", "value": "2"}], "twice"),
    ],
)
def test_mcp_params_are_bounded(params, why):
    out = validate_step(_mcp(params), scope(), POLICY_MCP, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "tool" and why in out.reason


def test_mcp_tool_takes_params_only():
    out = validate_step(_mcp([], selector="up"), scope(), POLICY_MCP, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "tool" and "params" in out.reason


def test_params_are_only_for_mcp_tools():
    raw = step(
        step="tool_call",
        tool="get_trace",
        args=_tool_args(trace_id="tr-1", params=[{"name": "x", "value": "y"}]),
    )
    out = validate_step(raw, scope(), POLICY_MCP, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "tool" and "params" in out.reason


def test_shell_tool_is_rejected_by_tool_layer():
    out = validate_step(
        step(step="tool_call", tool="shell", args=_tool_args(selector="rm -rf /")), scope(), POLICY, budget(), now=1.0
    )
    assert isinstance(out, Rejection) and out.layer == "tool"


def test_write_tool_without_dry_run_and_key_is_rejected():
    raw = step(
        step="tool_call",
        tool="open_revert_pr",
        args=_tool_args(candidate_id="C1", target="DestinationRule/ledger-service", field="f", desired="200"),
    )
    out = validate_step(raw, scope(), POLICY, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "tool" and "idempotency_key" in out.reason


def test_plan_target_outside_run_scope_is_rejected():
    raw = step(
        step="propose_plan",
        plan=[
            {
                "ladder_level": "roll_back",
                "action": "patch_field",
                "target": "DestinationRule/fx-rates-cache",
                "field": "f",
                "desired": "1",
                "evidence_ids": ["E1"],
            }
        ],
    )
    out = validate_step(raw, scope(), POLICY, budget(), now=1.0)
    assert isinstance(out, Rejection) and out.layer == "tool" and "scope" in out.reason


def test_tool_call_budget_is_enforced():
    led = BudgetLedger(
        BudgetLimits(
            max_agent_steps=12, max_tool_calls=1, max_tokens=60000, max_wall_clock_seconds=300, max_identical_plans=2
        ),
        started_at=0.0,
    )
    raw = step(step="tool_call", tool="get_trace", args=_tool_args(trace_id="tr-a01"))
    assert isinstance(validate_step(raw, scope(), POLICY, led, now=1.0), ValidStep)
    out = validate_step(raw, scope(), POLICY, led, now=2.0)
    assert isinstance(out, Rejection) and out.layer == "budget"


@pytest.mark.parametrize("limit,used,expect_ok", [(12, 11, True), (12, 12, False)])
def test_step_budget_reservation(limit, used, expect_ok):
    led = BudgetLedger(
        BudgetLimits(
            max_agent_steps=limit,
            max_tool_calls=30,
            max_tokens=60000,
            max_wall_clock_seconds=300,
            max_identical_plans=2,
        ),
        started_at=0.0,
    )
    for _ in range(used):
        assert led.reserve_step(now=1.0).ok
    assert led.reserve_step(now=1.0).ok is expect_ok


def test_wall_clock_budget():
    led = budget()
    assert led.reserve_step(now=299.0).ok
    v = led.reserve_step(now=301.0)
    assert not v.ok and v.layer == "budget" and "wall" in v.reason


def test_token_budget():
    led = budget()
    led.record_tokens(59_000)
    assert led.reserve_step(now=1.0).ok
    led.record_tokens(2_000)
    assert not led.reserve_step(now=1.0).ok


# ---- role-scoped output (the provider only generates the fields a role needs; the validator stays strict) ----------


def test_provider_schema_for_attributor_has_no_plan_or_tool_args():
    sch = provider_schema("attributor")
    assert set(sch["required"]) == {"step", "ranking", "intent", "claims", "question", "summary", "injection"}
    assert sch["properties"]["step"]["enum"] == ["propose_attribution", "ask_operator"]
    assert sch["properties"]["ranking"] == STEP_SCHEMA["properties"]["ranking"]


def test_role_scoped_output_is_completed_with_neutral_defaults():
    raw = json.dumps(
        {
            "step": "propose_attribution",
            "ranking": [],
            "intent": None,
            "claims": [],
            "question": "",
            "summary": "s",
            "injection": [],
        }
    )
    out = validate_step(raw, scope(), POLICY, budget(), now=1.0, role="attributor")
    assert isinstance(out, ValidStep) and out.step["plan"] == [] and out.step["tool"] is None


def test_role_scoped_output_still_requires_the_role_fields():
    raw = json.dumps(
        {"step": "propose_attribution", "intent": None, "claims": [], "question": "", "summary": "s", "injection": []}
    )
    out = validate_step(raw, scope(), POLICY, budget(), now=1.0, role="attributor")
    assert isinstance(out, Rejection) and out.layer == "output" and "ranking" in out.reason


def test_step_type_outside_the_role_is_rejected():
    raw = step(
        step="propose_plan",
        plan=[
            {
                "ladder_level": "roll_back",
                "action": "patch_field",
                "target": "DestinationRule/ledger-service",
                "field": "f",
                "desired": "1",
                "evidence_ids": ["E1"],
            }
        ],
    )
    out = validate_step(raw, scope(), POLICY, budget(), now=1.0, role="attributor")
    assert isinstance(out, Rejection) and out.layer == "output" and "not allowed for role" in out.reason


def test_candidate_alias_cited_as_evidence_maps_to_its_change_record_and_nothing_else():
    sc = RunScope(run_id="r2", targets=frozenset({"DestinationRule/ledger-service"}))
    for sid, sig in (("MET-A4", "metric"), ("CFG-014", "change"), ("CFG-009", "change")):
        sc.evidence.add(_rec(sid, sig))
    sc.candidates.add_candidate("git:a41f9c2", {"target": "DestinationRule/ledger-service", "evidence": ["E2"]})
    sc.candidates.add_candidate("git:7c21e0b", {"target": "DestinationRule/ledger-service", "evidence": ["E3"]})
    raw = step(
        claims=[
            {"text": "older raise cannot overflow", "kind": "ruled_out", "evidence_ids": ["C2"], "candidate_id": "C2"}
        ]
    )
    out = validate_step(raw, sc, POLICY, budget(), now=1.0)
    assert isinstance(out, ValidStep), out
    assert out.step["claims"][0]["evidence_ids"] == ["E3"]
    assert any("C2 cited as evidence" in n for n in out.notes)
    still_bad = step(claims=[{"text": "x", "kind": "mechanism", "evidence_ids": ["C2", "E99"], "candidate_id": None}])
    rej = validate_step(still_bad, sc, POLICY, budget(), now=1.0)
    assert isinstance(rej, Rejection) and rej.layer == "output" and "E99" in rej.reason
