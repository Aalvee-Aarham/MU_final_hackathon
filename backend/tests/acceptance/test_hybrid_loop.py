"""The 18-step investigation's model layer end to end, with labelled stand-ins: an HTTP stand-in for Laya (step 8) and
a scripted generative model per role (steps 9-12). Real Laya + SmolLM2 runs are recorded as evidence by the eval runner.
What is asserted here is code: what the loop accepts, refuses, falls back on, and that it never acts."""

from __future__ import annotations

import json
import time

import pytest
from support.laya_stub import laya_stub

from ops.adapters.reasoning import ReasoningUnavailable
from ops.adapters.reasoning.hybrid import HybridReasoning
from ops.adapters.reasoning.laya import LayaTriage
from ops.application.investigate import investigate
from ops.entrypoints import composition
from ops.entrypoints.composition import build_case

pytestmark = pytest.mark.usefixtures("fixtures_present")


def case_of(ds: str):
    return build_case(ds, run_id=f"t-hy-{ds.replace('/', '-')}-{time.time_ns()}", source="fixture")


def alias(case, ref):
    return next(case.candidate_alias[c.key] for c in case.candidates if c.change_ref == ref)


class ScriptedRoles:
    """Stand-in generative model (labelled): answers each role with a fixed policy."""

    name = "scripted"

    def __init__(self, cause: str, *, pick_first_shown: bool = False, fail_on: str | None = None):
        self.cause, self.pick_first, self.fail_on = cause, pick_first_shown, fail_on
        self.roles: list[str] = []
        self.last_meta = {"adapter": "scripted", "ai": True, "model": "scripted", "tokens": 10}

    def step(self, ctx):
        role = ctx["role"]
        self.roles.append(role)
        if role == self.fail_on:
            raise ReasoningUnavailable("stand-in outage")
        if role == "predictor":
            return json.dumps(
                {
                    "predictions": [
                        {
                            "candidate_id": c["id"],
                            "mechanism": "http1_pool_overflow",
                            "failing_service": "ledger-service",
                            "timing": "before_onset",
                        }
                        for c in ctx["candidates"]
                    ]
                }
            )
        if role == "proposer":
            pick = ctx["candidates"][0]["id"] if self.pick_first else self.cause
            preds = [p["id"] for p in ctx["predictions"] if p["candidate_id"] == pick and p["verdict"] == "confirmed"]
            return json.dumps(
                {
                    "candidate_id": pick,
                    "decision": "propose",
                    "prediction_ids": preds,
                    "evidence_ids": [e["alias"] for e in ctx["evidence"][:2]],
                    "summary": "pool limit cut before the onset",
                }
            )
        if role == "explainer":
            return json.dumps(
                {"sentences": [{"text": "{target} changed {field_change} before {onset}.", "cites": ["P1"]}]}
            )
        raise AssertionError(role)


def run(case, model, laya_choice="ready", kill=None):
    h = HybridReasoning(
        LayaTriage("http://127.0.0.1:8092", transport=laya_stub(laya_choice)), model, name="laya_scripted"
    )
    return investigate(
        case,
        h,
        policy=composition.guardrail_policy(),
        budget=composition.budget_ledger(),
        fallback=composition.reasoning_adapter("rules"),
        max_attempts=composition.max_attempts(),
        kill_switch=kill,
    )


def test_unanimous_supported_vote_becomes_a_proposal_that_still_passed_every_gate():
    case = case_of("corrected/A")
    model = ScriptedRoles(alias(case, "a41f9c2"))
    r = run(case, model, laya_choice="logs")
    p = r.proposal
    assert not p.declined and p.candidates[0]["change_ref"] == "a41f9c2" and p.ai and r.accepted
    assert r.actions == [] and not r.fallback_used
    d = r.deliberation
    assert d["decision"]["decision"] == "propose" and d["decision"]["agreement"].endswith("unanimous")
    assert d["explanation"]["source"].startswith("model") and "{" not in d["explanation"]["sentences"][0]["text"]
    assert d["reads"] and d["reads"][0]["tool"] == "query_logs"  # Laya's pick, run by code
    roles = [t["role"] for t in r.trajectory]
    assert roles[0] == "triage" and roles.count("proposer") == 2 and roles[-1] == "explainer"
    assert model.roles.count("triage") == 0  # Laya served triage; the generative model never did
    assert all(e["type"] != "guard_rejected" for e in r.events)


def test_order_sensitive_answers_become_request_review():
    case = case_of("corrected/A")
    r = run(case, ScriptedRoles(alias(case, "a41f9c2"), pick_first_shown=True))
    assert r.proposal.declined and r.deliberation["decision"]["decision"] == "request_review"
    assert "disagree" in r.deliberation["decision"]["reason"]
    assert r.proposal.question.startswith("Confirm before proposing")  # code still admits the top candidate
    assert r.actions == []


def test_model_outage_falls_back_to_rules_labelled_never_as_ai():
    case = case_of("corrected/A")
    r = run(case, ScriptedRoles(alias(case, "a41f9c2"), fail_on="predictor"))
    assert r.fallback_used and not r.proposal.ai and r.proposal.adapter == "rules"
    assert any(e["type"] == "adapter_degraded" for e in r.events)


def test_kill_switch_means_no_model_call_and_no_ai_proposal():
    case = case_of("corrected/A")
    model = ScriptedRoles(alias(case, "a41f9c2"))
    r = run(case, model, kill=lambda: True)
    assert model.roles == [] and not r.proposal.ai and r.actions == []
