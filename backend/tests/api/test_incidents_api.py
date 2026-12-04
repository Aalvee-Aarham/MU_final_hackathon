"""HTTP contract of the durable incident API (plan.md §7.1, statement §12): status codes, error envelope, the
Idempotency-Key header, human-only identities and the read models. Runs on the in-memory store double."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from support import fixture_facts as ff
from support.memory_store import MemoryStore

from ops.adapters import policy_config
from ops.adapters.clock import FixedClock
from ops.domain.capabilities import Actor
from ops.entrypoints import bootstrap
from ops.entrypoints.api import app

client = TestClient(app)
SRE = {"X-Demo-User": "sre.rahim", "X-Demo-Role": "sre"}
PLAT = {"X-Demo-User": "platform.nadia", "X-Demo-Role": "platform"}
MGR = {"X-Demo-User": "mgr.lima", "X-Demo-Role": "manager"}


@pytest.fixture
def svc():
    s = bootstrap.build(MemoryStore(), FixedClock(datetime(2026, 12, 4, 4, 0, tzinfo=UTC)), policy_config.load())
    bootstrap.override(s)
    yield s
    bootstrap.override(None)


def proposed(svc) -> str:
    iid = svc.commands.dispatch(ff.open_command(ff.compact_doc("corrected/A")), Actor("pipeline", "system")).body[
        "incident_id"
    ]
    svc.commands.dispatch(
        {
            "type": "propose_attribution",
            "incident_id": iid,
            "decision": "propose",
            "candidates": [ff.compact_cause("corrected/A", "a41f9c2")],
        },
        Actor("agent", "agent"),
    )
    return iid


def planned(svc):
    iid = proposed(svc)
    assert (
        client.post(
            f"/incidents/{iid}/attribution",
            headers=SRE,
            json={"decision": "confirm", "candidate_id": "C1", "rationale": "fits"},
        ).status_code
        == 200
    )
    p = client.post(f"/incidents/{iid}/plans", headers=SRE, json={}).json()
    return iid, p, {"plan_id": p["plan_id"], "action_id": p["guard_results"][0]["action_id"]}


def test_full_http_slice(svc, fixtures_present):
    iid, p, act = planned(svc)
    r = client.post(f"/incidents/{iid}/actions", headers=SRE | {"Idempotency-Key": "H-1"}, json=act)
    assert r.status_code == 409 and r.json()["error"] == "APPROVAL_MISSING"
    assert (
        client.post(
            f"/incidents/{iid}/approvals", headers=PLAT, json={"plan_digest": p["digest"], "rationale": "ok"}
        ).status_code
        == 200
    )
    r = client.post(f"/incidents/{iid}/actions", headers=SRE | {"Idempotency-Key": "H-1"}, json=act)
    assert r.status_code == 202 and "X-Idempotent-Replay" not in r.headers
    again = client.post(f"/incidents/{iid}/actions", headers=SRE | {"Idempotency-Key": "H-1"}, json=act)
    assert again.status_code == 200 and again.headers["X-Idempotent-Replay"] == "true"
    doc = client.get(f"/incidents/{iid}", headers=MGR).json()
    assert doc["status"] == "EXECUTING" and any(h["type"] == "action_replayed" for h in doc["history"])
    traj = client.get(f"/incidents/{iid}/trajectory", headers=MGR)
    assert traj.status_code == 200
    r = client.post(f"/incidents/{iid}/closure", headers=SRE, json={"rationale": "done"})
    assert r.status_code == 409 and r.json()["error"] == "VERIFICATION_REQUIRED"


def test_error_envelope_shape(svc):
    r = client.get("/incidents/INC-missing", headers=MGR)
    body = r.json()
    assert r.status_code == 404 and set(body) >= {"error", "message", "detail"} and body["error"] == "NOT_FOUND"


def test_identity_is_required_and_human_only(svc):
    assert client.get("/incidents").status_code == 403
    for role in ("agent", "system", "root"):
        r = client.get("/incidents", headers={"X-Demo-User": "x", "X-Demo-Role": role})
        assert r.status_code == 403 and r.json()["error"] == "FORBIDDEN_ROLE"


def test_execute_needs_an_idempotency_key_and_matching_values(svc, fixtures_present):
    iid, _, act = planned(svc)
    r = client.post(f"/incidents/{iid}/actions", headers=SRE, json=act)
    assert r.status_code == 422 and r.json()["error"] == "VALIDATION_ERROR"
    r = client.post(
        f"/incidents/{iid}/actions", headers=SRE | {"Idempotency-Key": "A"}, json=act | {"idempotency_key": "B"}
    )
    assert r.status_code == 422


def test_unknown_body_fields_and_bad_enums_are_422(svc, fixtures_present):
    iid = proposed(svc)
    for path, body in (
        (f"/incidents/{iid}/attribution", {"decision": "confirm", "sudo": True}),
        (f"/incidents/{iid}/attribution", {"decision": "obey"}),
        (f"/incidents/{iid}/autonomy", {"level": "L9"}),
        ("/control/flags", {"flag": "rm_rf", "value": True}),
    ):
        r = client.post(path, headers=SRE, json=body)
        assert r.status_code == 422 and r.json()["error"] == "VALIDATION_ERROR", path


def test_manager_reads_but_cannot_act(svc, fixtures_present):
    iid = proposed(svc)
    assert client.get("/incidents", headers=MGR).json()["items"][0]["incident_id"] == iid
    r = client.post(f"/incidents/{iid}/attribution", headers=MGR, json={"decision": "confirm", "candidate_id": "C1"})
    assert r.status_code == 403 and "held by" in r.json()["detail"]


def test_lifecycle_verbs_and_autonomy_routes(svc, fixtures_present):
    iid, _, _ = planned(svc)
    r = client.post(f"/incidents/{iid}/autonomy", headers=SRE, json={"level": "L2", "reason": "drill"})
    assert r.status_code == 200
    assert client.post(f"/incidents/{iid}/escalate", headers=SRE, json={"reason": "need db team"}).status_code == 200
    assert client.post(f"/incidents/{iid}/resume", headers=SRE, json={"reason": "db team done"}).status_code == 200
    assert client.post(f"/incidents/{iid}/teleport", headers=SRE, json={"reason": "x"}).status_code == 422
    r = client.patch(f"/incidents/{iid}", headers=SRE, json={"severity": "SEV-2", "reason": "canary only"})
    assert r.status_code == 200 and client.get(f"/incidents/{iid}", headers=MGR).json()["severity"] == "SEV-2"


def test_kill_switch_and_control_read(svc):
    assert client.post("/control/kill-switch", headers=MGR, json={"on": True, "rationale": "x"}).status_code == 403
    assert client.post("/control/kill-switch", headers=SRE, json={"on": True, "rationale": "drill"}).status_code == 200
    ctl = client.get("/control", headers=MGR).json()["control"]["kill_switch"]
    assert ctl["value"]["on"] is True and ctl["value"]["by"] == "sre.rahim"


def test_history_by_entity(svc, fixtures_present):
    iid = proposed(svc)
    r = client.get(f"/history/incident:{iid}", headers=MGR)
    assert r.status_code == 200 and r.json()["events"][0]["type"] == "incident_detected"


def test_request_id_is_echoed(svc):
    assert client.get("/incidents", headers=MGR | {"X-Request-Id": "req-7"}).headers["X-Request-Id"] == "req-7"


def test_runs_store_the_dataset_and_refuse_live_or_unknown(svc, fixtures_present):
    r = client.post("/runs", headers=SRE, json={"dataset": "corrected/A"})
    assert r.status_code == 202 and r.json()["reading"] == "corrected" and r.json()["request_rows"] > 0
    run = client.get(f"/runs/{r.json()['run_id']}", headers=MGR)
    assert run.status_code == 200 and run.json()["fixture_sha256"] == r.json()["fixture_sha256"]
    assert client.post("/runs", headers=SRE, json={"source": "live", "dataset": "x"}).status_code == 503
    assert client.post("/runs", headers=SRE, json={"dataset": "corrected/ZZ"}).status_code == 404
    assert client.post("/runs", headers=MGR, json={"dataset": "corrected/A"}).status_code == 403
