"""R4 (issue #6 task 1): scenarios E and H have no config/deploy cause, so the analyzer declines. A human corrects the
cause through CommandService and the rest of the lifecycle runs on that correction:

- E (crashed replica): pod_crash on the named Pod -> quarantine that replica (approval) -> applied -> verified -> close.
- H (upstream dependency): dependency_failure -> escalate rung -> ESCALATED with the full evidence bundle, no retry.

The corrected candidates below are oracle knowledge read from the organizer's expected answers; nothing in `src/` knows
them."""

from __future__ import annotations

import pytest
from support.worker_env import AGENT, PLAT, SRE, make

from ops.domain.errors import DomainError

pytestmark = pytest.mark.usefixtures("fixtures_present")
POD = "payments-api-7d9f8c6b5-x4k2p"


def _declined(env, dataset: str) -> str:
    run = env.svc.runs.start({"source": "fixture", "dataset": dataset}, SRE)
    env.worker().drain()
    iid = f"INC-{run['run_id'].removeprefix('R-')}"
    doc = env.doc(iid)
    assert doc["attribution"]["confirmed"] is None and doc["attribution"]["declined"], "analyzer must decline"
    return iid


def _correct(env, iid: str, mechanism: str, target: dict, *, refs=("E1",), actor=SRE):
    cand = {
        "candidate_id": "H1",
        "mechanism": mechanism,
        "target": target,
        "evidence_refs": list(refs),
        "ruled_out": ["no config or deploy change explains the signature"],
    }
    return env.d(
        {
            "type": "review_attribution",
            "incident_id": iid,
            "decision": "correct",
            "candidate": cand,
            "rationale": "human reading of the evidence",
        },
        actor,
    )


def _execute(env, iid: str, plan: dict, key: str = "K-1"):
    r = env.d(
        {
            "type": "execute",
            "incident_id": iid,
            "plan_id": plan["plan_id"],
            "action_id": plan["guard_results"][0]["action_id"],
            "idempotency_key": key,
        }
    )
    assert r.status_code == 202, r.body
    return env.worker().drain()


def test_e_corrected_to_pod_crash_quarantines_one_replica_and_closes_by_a_human(tmp_path):
    env = make(tmp_path)
    iid = _declined(env, "corrected/E")
    doc = env.doc(iid)
    assert doc["severity"] == "SEV-2"
    assert any(POD in r["summary"] for r in doc["evidence"]["records"]), "the crashed pod is named in the evidence"
    assert doc["budget"] is None  # unknown, not a fabricated zero burn

    assert _correct(env, iid, "pod_crash", {"kind": "Pod", "name": POD}).status_code == 200
    assert env.doc(iid)["attribution"]["confirmed"]["target"] == {"kind": "Pod", "name": POD}

    plan = env.d({"type": "propose_plan", "incident_id": iid}).body
    assert plan["combined"] == "AWAITING_APPROVAL" and plan["guard_results"][0]["action_id"].endswith(":quarantine")
    action = env.doc(iid)["plan"]["actions"][0]
    # blast radius is that one replica: a single field on the named Pod, never the service
    assert action["target"]["kind"] == "Pod" and action["target"]["name"] == POD
    assert [c["path"] for c in action["changes"]] == ["endpoints.serving"]

    with pytest.raises(DomainError):  # nothing runs before a named human approves
        _execute(env, iid, plan)
    env.d({"type": "approve", "incident_id": iid, "plan_digest": plan["digest"], "rationale": "one replica"}, PLAT)
    out = _execute(env, iid, plan)
    assert [(o["kind"], o["status"]) for o in out] == [("execute_action", "done"), ("verify_action", "done")]

    doc = env.doc(iid)
    (ex,) = doc["executions"].values()
    assert ex["status"] == "applied" and ex["receipt"]["after"] == {"endpoints.serving": "false"}
    assert doc["status"] == "VERIFYING"  # the system never closes on its own
    v = doc["verifications"][-1]
    assert (v["cause_removed"], v["symptom_resolved"], v["hold"]) == (True, True, True)

    r = env.d({"type": "close", "incident_id": iid, "rationale": "replica quarantined, SLI back"})
    assert r.body["status"] == "RESOLVED" and env.doc(iid)["status"] == "RESOLVED"


def test_h_corrected_to_dependency_failure_escalates_with_the_full_bundle_once(tmp_path):
    env = make(tmp_path)
    iid = _declined(env, "corrected/H")
    assert (
        _correct(
            env, iid, "dependency_failure", {"kind": "Service", "name": "ledger-service"}, refs=("E1", "E2")
        ).status_code
        == 200
    )

    plan = env.d({"type": "propose_plan", "incident_id": iid}).body
    assert plan["combined"] == "ALLOWED" and plan["guard_results"][0]["action_id"].endswith(":escalate")
    out = _execute(env, iid, plan)
    assert [(o["kind"], o["status"], o.get("outcome")) for o in out] == [("execute_action", "done", "escalated")]
    assert env.worker().drain() == []  # no retry loop

    doc = env.doc(iid)
    assert doc["status"] == "ESCALATED"
    (ex,) = doc["executions"].values()
    assert ex["status"] == "escalated" and ex["receipt"]["provenance"].startswith("none")
    bundle = doc["escalation"]["evidence_bundle"]
    assert bundle["cause"]["mechanism"] == "dependency_failure"
    assert bundle["declined"] and bundle["plan"] and bundle["executions"]
    assert {r["alias"] for r in bundle["evidence"]["records"]} >= {"E1", "E2"}
    # platform status and history stay readable after escalation
    assert env.types(iid)[-1] == "incident_escalated" and doc["history"]
    assert env.svc.queries.incident(iid)["status"] == "ESCALATED"


def test_correction_rejects_unknown_mechanism_and_uncited_evidence(tmp_path):
    env = make(tmp_path)
    iid = _declined(env, "corrected/E")
    for mechanism, refs, field in (("gremlins", ("E1",), "mechanism"), ("pod_crash", ("E999",), "evidence")):
        with pytest.raises(DomainError) as e:
            _correct(env, iid, mechanism, {"kind": "Pod", "name": POD}, refs=refs)
        assert e.value.code == "VALIDATION_ERROR" and field in (e.value.message + e.value.detail)
    assert env.doc(iid)["attribution"]["confirmed"] is None


def test_agent_cannot_correct_a_cause(tmp_path):
    env = make(tmp_path)
    iid = _declined(env, "corrected/E")
    with pytest.raises(DomainError):
        _correct(env, iid, "pod_crash", {"kind": "Pod", "name": POD}, actor=AGENT)
    assert env.doc(iid)["attribution"]["confirmed"] is None


def test_quarantine_without_a_named_pod_is_never_executed_automatically(tmp_path):
    env = make(tmp_path)
    iid = _declined(env, "corrected/E")
    assert _correct(env, iid, "pod_crash", {"kind": "Service", "name": "payments-api"}).status_code == 200
    plan = env.d({"type": "propose_plan", "incident_id": iid}).body
    assert plan["combined"] != "ALLOWED"
    assert not env.doc(iid)["plan"]["actions"][0]["changes"]
