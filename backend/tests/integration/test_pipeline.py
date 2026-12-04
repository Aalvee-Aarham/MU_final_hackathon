"""The worker pipeline (observe -> correlate -> attribute) turns a replay run into an incident through commands only.
Which commit is the cause is oracle knowledge held by this test (plan.md §18); `src/` never sees it."""

from __future__ import annotations

import pytest
from support.worker_env import AGENT, PLAT, SRE, make

from ops.domain.errors import DomainError


def _run(env, dataset):
    run = env.svc.runs.start({"source": "fixture", "dataset": dataset}, SRE)
    env.worker().drain()
    return run["run_id"], f"INC-{run['run_id'].removeprefix('R-')}"


def test_run_opens_an_incident_with_a_proposal_a_human_confirms(tmp_path, fixtures_present):
    env = make(tmp_path)
    run_id, iid = _run(env, "corrected/A")
    run_types = [e["type"] for e in env.store.events(f"run:{run_id}")]
    assert run_types.count("stage_completed") == 2 and "indicator_computed" in run_types
    doc = env.doc(iid)
    assert doc["status"] == "ATTRIBUTING" and doc["severity"] == "SEV-1"
    top = doc["attribution"]["proposals"][-1]["candidates"][0]
    assert top["change_ref"] == "a41f9c2" and {c["field"].split(".")[-1] for c in top["changes"]} == {
        "maxConnections",
        "http1MaxPendingRequests",
    }
    assert top["ruled_out"] and top["evidence_refs"]
    types = env.types(iid)
    assert {"evidence_collected", "agent_step", "attribution_detail", "cause_attributed"} <= set(types)
    # the agent proposed; it can never confirm its own proposal
    with pytest.raises(DomainError):
        env.d(
            {
                "type": "review_attribution",
                "incident_id": iid,
                "decision": "confirm",
                "candidate_id": top["candidate_id"],
                "rationale": "self",
            },
            AGENT,
        )
    env.d(
        {
            "type": "review_attribution",
            "incident_id": iid,
            "decision": "confirm",
            "candidate_id": top["candidate_id"],
            "rationale": "matches",
        }
    )
    p = env.d({"type": "propose_plan", "incident_id": iid}).body
    assert p["combined"] == "AWAITING_APPROVAL"  # human change 10 min before decision time (D9)
    env.d({"type": "approve", "incident_id": iid, "plan_digest": p["digest"], "rationale": "ok"}, PLAT)
    r = env.d(
        {
            "type": "execute",
            "incident_id": iid,
            "plan_id": p["plan_id"],
            "action_id": p["guard_results"][0]["action_id"],
            "idempotency_key": "K-1",
        }
    )
    assert r.status_code == 202


def test_rerun_of_the_same_run_never_opens_a_second_incident(tmp_path, fixtures_present):
    env = make(tmp_path)
    run_id, iid = _run(env, "advanced/I")
    before = env.types(iid)
    from ops.entrypoints.pipeline import Pipeline

    out = Pipeline(env.svc).attribute_stage(
        {"run_id": run_id, "dataset": "advanced/I", "observe": {"triggers": [{"service": "payments-api"}]}}
    )
    assert out.get("skipped") and env.types(iid) == before


def test_declined_proposal_keeps_candidates_for_human_review(tmp_path, fixtures_present):
    env = make(tmp_path)
    _, iid = _run(env, "corrected/G")
    doc = env.doc(iid)
    assert doc["status"] == "NEEDS_REVIEW" and doc["attribution"]["declined"]
    props = doc["attribution"]["proposals"]
    assert props and props[-1]["declined"] and props[-1]["candidates"][0]["change_ref"] == "a41f9c2"
    assert props[-1]["candidates"][0]["target"]["path"]  # the PR saga patches this file
