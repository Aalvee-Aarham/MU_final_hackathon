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
