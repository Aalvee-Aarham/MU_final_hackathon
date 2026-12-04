"""PATCH /slo/config against a real PostgreSQL (D24). Skipped unless DATABASE_URL points at a migrated database:

DATABASE_URL=postgresql://chabagan:change-me@127.0.0.1:5433/chabagan uv run pytest tests/integration
"""

from __future__ import annotations

import os

import psycopg
import pytest
from fastapi.testclient import TestClient

from ops.adapters import config_store
from ops.entrypoints.api import app

URL = os.environ.get("DATABASE_URL")
client = TestClient(app)
SRE = {"X-Demo-Role": "sre", "X-Demo-User": "pytest"}


def _reachable() -> bool:
    if not URL:
        return False
    try:
        with psycopg.connect(URL, connect_timeout=2) as c:
            c.execute("SELECT 1 FROM config_versions LIMIT 1")
        return True
    except psycopg.Error:
        return False


pytestmark = pytest.mark.skipif(not _reachable(), reason="DATABASE_URL unset or config_versions not migrated")


@pytest.fixture(autouse=True)
def clean():
    def wipe():
        with psycopg.connect(URL) as c:
            c.execute("DELETE FROM config_versions WHERE kind = 'slo' AND created_by = 'pytest'")

    wipe()
    yield
    wipe()


def test_patch_creates_version_and_previews_recompute(fixtures_present):
    before = client.get("/preview/slo", params={"dataset": "corrected/A"}).json()
    r = client.patch("/slo/config", json={"objective": 0.99, "rationale": "pytest: loosen"}, headers=SRE)
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["changes"] == [{"path": "services.payments-api.objective", "before": 0.999, "after": 0.99}]
    after = client.get("/preview/slo", params={"dataset": "corrected/A"}).json()
    assert before["slo"]["burn"] == pytest.approx(142.0) and after["slo"]["burn"] == pytest.approx(14.2)
    assert after["labels"]["config_version"]["version"] == v["version"]
    slo = client.get("/slo").json()
    assert slo["version"]["source"] == "store" and slo["services"]["payments-api"]["objective"] == 0.99
    hist = client.get("/slo/versions").json()["versions"]
    assert hist[0]["version"] == v["version"] and hist[0]["rationale"] == "pytest: loosen"


def test_exclusion_toggle_and_stale_version_refused(fixtures_present):
    r1 = client.patch("/slo/config", json={"exclusions": {"canary-route": False}, "rationale": "pytest"}, headers=SRE)
    assert r1.status_code == 200
    body = client.get("/preview/slo", params={"dataset": "corrected/B"}).json()
    assert body["slo"]["eligible_errors"] == 4260  # canary failures count again under the stored version
    stale = client.patch(
        "/slo/config",
        json={"objective": 0.995, "rationale": "pytest", "expected_version": r1.json()["based_on"]},
        headers=SRE,
    )
    assert stale.status_code == 409 and stale.json()["error"] == "INVALID_TRANSITION"


def test_role_and_validation_refusals():
    assert client.patch("/slo/config", json={"objective": 0.99, "rationale": "x"}).status_code == 403
    owner = {"X-Demo-Role": "owner"}
    assert client.patch("/slo/config", json={"objective": 0.99, "rationale": "x"}, headers=owner).status_code == 403
    for bad in ({"objective": 1.0}, {"objective": "high"}, {"nope": 1}, {"exclusions": {"ghost": True}}):
        r = client.patch("/slo/config", json={**bad, "rationale": "x"}, headers=SRE)
        assert r.status_code == 422, (bad, r.text)
    assert client.patch("/slo/config", json={"objective": 0.98}, headers=SRE).status_code == 422  # no rationale


def test_store_down_reads_fall_back_and_writes_fail_closed(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody:x@127.0.0.1:1/none")
    cfg, meta = config_store.current()
    assert meta["label"] == "DEGRADED" and cfg["services"]
    r = client.patch("/slo/config", json={"objective": 0.99, "rationale": "pytest"}, headers=SRE)
    assert r.status_code == 503 and r.json()["error"] == "DEGRADED_DEPENDENCY"
