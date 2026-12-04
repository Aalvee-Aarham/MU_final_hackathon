"""Alertmanager webhook -> run (roadmap #1). A firing alert, authenticated by a bearer token, starts one replay run
chosen by the labelled demo routing in config/alerts.yaml (live runs are not wired yet). Redelivery of the same alert
(same fingerprint and startsAt) starts nothing new, also across two API instances: the claim is an event-stream append
in the run's own transaction."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from support.memory_store import MemoryStore

from ops.adapters import policy_config
from ops.adapters.clock import FixedClock
from ops.entrypoints import bootstrap
from ops.entrypoints.api import app

client = TestClient(app)
TOKEN = "t0ken-for-tests"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def svc(monkeypatch):
    monkeypatch.setenv("ALERT_WEBHOOK_TOKEN", TOKEN)
    s = bootstrap.build(MemoryStore(), FixedClock(datetime(2026, 12, 4, 4, 0, tzinfo=UTC)), policy_config.load())
    bootstrap.override(s)
    yield s
    bootstrap.override(None)


def alert(status="firing", fingerprint="fp-1", **labels):
    labels = {"alertname": "PaymentsApiErrorBudgetBurn", "service": "payments-api", "severity": "page", **labels}
    return {
        "status": status,
        "labels": labels,
        "annotations": {"summary": "payments-api burning error budget 14.4x"},
        "startsAt": "2026-12-04T03:58:00Z",
        "endsAt": "0001-01-01T00:00:00Z",
        "fingerprint": fingerprint,
    }


def payload(*alerts, status="firing"):
    return {
        "version": "4",
        "groupKey": "{}:{alertname=x}",
        "status": status,
        "receiver": "cha-bagan",
        "groupLabels": {},
        "commonLabels": {},
        "commonAnnotations": {},
        "externalURL": "http://am",
        "alerts": list(alerts),
    }


def runs(svc):
    return [e for e in svc.store.data["events"] if e["type"] == "run_started"]


def test_firing_alert_starts_one_run_as_the_system_identity(svc, fixtures_present):
    r = client.post("/integrations/alertmanager", json=payload(alert()), headers=AUTH)
    assert r.status_code == 202, r.text
    out = r.json()["alerts"][0]
    assert out["outcome"] == "started" and out["run_id"].startswith("R-")
    (ev,) = runs(svc)
    assert (ev["actor"], ev["role"]) == ("alertmanager", "system")
    assert ev["payload"]["dataset"] == out["dataset"]
    assert ev["payload"]["trigger"]["alertname"] == "PaymentsApiErrorBudgetBurn"
    assert ev["payload"]["trigger"]["routing"].startswith("demo")
    assert [o["kind"] for o in svc.store.data["outbox"]] == ["run_pipeline"]


def test_redelivery_starts_nothing_new(svc, fixtures_present):
    first = client.post("/integrations/alertmanager", json=payload(alert()), headers=AUTH).json()
    again = client.post("/integrations/alertmanager", json=payload(alert()), headers=AUTH)
    assert again.status_code == 202
    assert again.json()["alerts"][0]["outcome"] == "duplicate"
    assert again.json()["alerts"][0]["run_id"] == first["alerts"][0]["run_id"]
    assert len(runs(svc)) == 1


def test_resolved_and_unrouted_alerts_start_nothing(svc, fixtures_present):
    body = payload(
        alert(status="resolved", fingerprint="fp-2"), alert(fingerprint="fp-3", alertname="DiskFull", service="nope")
    )
    out = client.post("/integrations/alertmanager", json=body, headers=AUTH).json()["alerts"]
    assert [a["outcome"] for a in out] == ["ignored_resolved", "unrouted"]
    assert runs(svc) == []


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": TOKEN}])
def test_missing_or_wrong_token_is_401(svc, headers):
    r = client.post("/integrations/alertmanager", json=payload(alert()), headers=headers)
    assert r.status_code == 401 and r.json()["error"] == "UNAUTHENTICATED"
    assert runs(svc) == []


def test_webhook_is_disabled_without_a_configured_token(svc, monkeypatch):
    monkeypatch.delenv("ALERT_WEBHOOK_TOKEN")
    r = client.post("/integrations/alertmanager", json=payload(alert()), headers=AUTH)
    assert r.status_code == 503 and runs(svc) == []


def test_malformed_payload_is_422(svc):
    r = client.post("/integrations/alertmanager", json={"alerts": "nope"}, headers=AUTH)
    assert r.status_code == 422
