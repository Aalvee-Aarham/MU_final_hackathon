"""Shadow mode (roadmap #4): the agent investigates and proposes and humans decide as usual, but no effect is ever
applied: the shadow_mode guard REFUSEs at planning, at execute and again in the worker right before the effect (a flag
flipped after the approval still stops it). The flag is shared state in the store, like the kill switch. GET
/shadow/report scores the agent against the recorded human verdicts and lists what would have run."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from support import worker_env as we

from ops.domain.errors import DomainError
from ops.entrypoints import bootstrap
from ops.entrypoints.api import app

SRE_HDR = {"X-Demo-User": "sre.rahim", "X-Demo-Role": "sre"}


@pytest.fixture
def env(tmp_path):
    e = we.make(tmp_path)
    bootstrap.override(e.svc)
    yield e
    bootstrap.override(None)


def shadow(env, on: bool):
    env.d({"type": "set_control_flag", "flag": "shadow_mode", "value": on})


def test_plan_in_shadow_mode_is_refused_with_what_would_run(env, fixtures_present):
    shadow(env, True)
    iid = env.open("corrected/A", "a41f9c2")
    p = env.d({"type": "propose_plan", "incident_id": iid}).body
    assert p["combined"] == "REFUSED"
    g = {r["guard"]: r for r in p["guard_results"][0]["results"]}["shadow_mode"]
    assert g["outcome"] == "REFUSE" and g["detail"]["would_run"] == "roll_back"


def test_flag_flipped_after_approval_still_stops_the_worker(env, fixtures_present):
    iid = env.open("corrected/A", "a41f9c2")
    env.plan_and_execute(iid)  # approved and accepted while shadow mode was off
    shadow(env, True)
    env.worker().drain()
    doc = env.doc(iid)
    action_id = next(iter(doc["executions"]))
    ex = doc["executions"][action_id]
    assert ex["status"] == "refused"
    assert [b["guard"] for b in ex["receipt"]["blocking"] if b["outcome"] == "REFUSE"] == ["shadow_mode"]
    assert doc["verification"] is None  # nothing applied, nothing to verify


def test_execute_is_refused_while_shadow_mode_is_on(env, fixtures_present):
    iid = env.open("corrected/A", "a41f9c2")
    p = env.d({"type": "propose_plan", "incident_id": iid}).body
    env.d({"type": "approve", "incident_id": iid, "plan_digest": p["digest"], "rationale": "ok"}, we.PLAT)
    shadow(env, True)
    with pytest.raises(DomainError) as e:
        env.d(
            {
                "type": "execute",
                "incident_id": iid,
                "plan_id": p["plan_id"],
                "action_id": p["guard_results"][0]["action_id"],
                "idempotency_key": "K-s",
            }
        )
    assert e.value.code == "POLICY_REFUSED"


def test_only_humans_with_control_rights_can_flip_it(env):
    with pytest.raises(DomainError) as e:
        env.d({"type": "set_control_flag", "flag": "shadow_mode", "value": True}, we.Actor("m", "manager"))
    assert e.value.code == "FORBIDDEN_ROLE"
    with pytest.raises(DomainError):
        env.d({"type": "set_control_flag", "flag": "shadow_mode", "value": "yes"})  # must be a boolean


def test_report_scores_the_agent_and_lists_what_would_have_run(env, fixtures_present):
    shadow(env, True)
    iid = env.open("corrected/A", "a41f9c2")
    env.d({"type": "propose_plan", "incident_id": iid})
    r = TestClient(app).get("/shadow/report", headers=SRE_HDR)
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["shadow_mode"]["on"] is True and "local" in rep["label"]
    # agent proposal vs human verdict, always with its denominator (this harness writes no pipeline proposal record)
    assert rep["agreement"]["numerator"] <= rep["agreement"]["denominator"]
    would = [w for w in rep["would_have_run"] if w["incident_id"] == iid]
    assert would and would[0]["rung"] == "roll_back" and would[0]["applied"] is False
