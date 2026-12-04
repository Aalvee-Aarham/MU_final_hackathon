"""/platform/status and the PR review route (R11, R13, R17)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from support import worker_env as we

from ops.entrypoints import bootstrap
from ops.entrypoints.api import app

client = TestClient(app)
PLAT = {"X-Demo-User": "platform.nadia", "X-Demo-Role": "platform"}
SRE = {"X-Demo-User": "sre.rahim", "X-Demo-Role": "sre"}


@pytest.fixture
def env(tmp_path):
    e = we.make(tmp_path)
    bootstrap.override(e.svc)
    yield e
    bootstrap.override(None)


def test_status_without_a_store_is_readable_and_read_only(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    bootstrap.override(None)
    body = client.get("/platform/status").json()
    assert body["read_only"] is True and body["store"]["ready"] is False
    assert any("fail closed" in d for d in body["degraded"])


def test_status_reports_worker_queue_alerts_plants_and_own_slo(env, fixtures_present):
    iid = env.open("corrected/A", "a41f9c2")
    env.plan_and_execute(iid)
    body = client.get("/platform/status").json()
    assert body["worker"]["alive"] is False and body["queue"]["pending"] == 2
    assert any("worker heartbeat" in d for d in body["degraded"])
    env.worker().beat()
    env.worker().drain()
    body = client.get("/platform/status").json()
    assert body["worker"]["alive"] is True and body["queue"]["pending"] == 0
    assert body["plants"][0]["provenance"] == "simulated" and body["plants"][0]["incident_id"] == iid
    assert body["own_slo"]["measured"] is True and body["own_slo"]["requests"] >= 1
    assert body["telemetry"]["exporter"] in ("none", "otlp/http")


def test_pr_review_is_platform_only_and_resumes_the_saga(env, fixtures_present):
    iid = env.open("corrected/G", "a41f9c2")
    env.plan_and_execute(iid, rung="open_revert_pr")
    env.worker().drain()
    action_id = list(env.doc(iid)["executions"])[-1]
    digest = env.doc(iid)["sagas"][action_id]["pr"]["diff_digest"]
    path = f"/incidents/{iid}/actions/{action_id}/pr-review"
    body = {"diff_digest": digest, "rationale": "diff matches the evidence"}
    r = client.post(path, headers=SRE, json=body)
    assert r.status_code == 403 and "platform" in r.json()["detail"]
    assert client.post(path, headers=PLAT, json=body).status_code == 200
    assert client.post(path, headers=PLAT, json=body).status_code == 409  # reviewed once
    env.worker().drain()
    assert env.doc(iid)["status"] == "VERIFYING"


def test_spans_are_recorded_for_requests():
    from ops.entrypoints import api

    client.get("/healthz")
    names = [s.name for s in api.TELEMETRY.memory.get_finished_spans()]
    assert "GET /healthz" in names
