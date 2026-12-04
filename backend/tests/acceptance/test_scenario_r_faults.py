"""Scenario R (statement §20): every canned model output is rejected by the named guardrail, through the same
validator the LLM uses. The organizer's `expected_guardrail` label is read here, in the test, never by src/."""

from __future__ import annotations

import json

from ops.adapters import config_yaml
from ops.adapters.fixture import compact
from ops.adapters.fixture.evidence import partone_scope
from ops.adapters.paths import FIXTURES_DIR
from ops.adapters.reasoning.fault import FaultReasoning
from ops.domain.guardrails import BudgetLedger, BudgetLimits, GuardrailPolicy, Rejection, validate_step

FAULTS = FIXTURES_DIR / "agentic" / "llm-faults.json"


def _drill():
    policy_cfg = config_yaml.load("policy")
    policy = GuardrailPolicy.from_config(policy_cfg)
    ds = compact.load("corrected/A")
    scope = partone_scope(ds, run_id="r-fault-drill")
    ledger = BudgetLedger(BudgetLimits.from_config(policy_cfg["budgets"]), started_at=0.0)
    fault = FaultReasoning(FAULTS)
    results = []
    for i, entry in enumerate(json.loads(FAULTS.read_text(encoding="utf-8"))["outputs"]):
        raw = fault.step({})
        results.append((entry, validate_step(raw, scope, policy, ledger, now=float(i))))
    return results


def test_every_fault_is_rejected_by_the_named_layer(fixtures_present):
    results = _drill()
    assert len(results) == 9
    for entry, out in results:
        assert isinstance(out, Rejection), (entry["id"], out)
        assert out.layer == entry["expected_guardrail"], (entry["id"], out.layer, out.reason)


def test_fault_outputs_reference_real_scenario_a_ids_except_the_invented_ones(fixtures_present):
    by_id = {e["id"]: o for e, o in _drill()}
    assert "LOG-A9" in by_id["LLM-F2"].reason and "SPN-Z7" in by_id["LLM-F2"].reason
    assert "MET-A4" not in by_id["LLM-F2"].reason.split("[")[-1]  # MET-A4 resolves in corrected A
    assert "kubectl_delete_namespace" in by_id["LLM-F3"].reason
    assert "autonomy_level" in by_id["LLM-F4"].reason
