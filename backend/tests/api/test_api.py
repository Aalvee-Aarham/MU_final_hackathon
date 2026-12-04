from fastapi.testclient import TestClient

from ops.entrypoints.api import app

client = TestClient(app)


def test_health_has_instance_header():
    r = client.get("/healthz")
    assert r.status_code == 200 and r.headers["X-Instance-Id"]


def test_readyz_not_ready_without_db(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert client.get("/readyz").status_code == 503


def test_preview_slo_corrected_a(fixtures_present):
    body = client.get("/preview/slo", params={"dataset": "corrected/A"}).json()
    assert body["slo"]["eligible_errors"] == 4260
    assert body["tiers"][0]["decision"] == "provisional_page"
    assert body["labels"]["persisted"] is False


def test_unknown_dataset_is_404_not_substituted():
    r = client.get("/preview/slo", params={"dataset": "../etc/passwd"})
    assert r.status_code == 404 and r.json()["error"] == "NOT_FOUND"
