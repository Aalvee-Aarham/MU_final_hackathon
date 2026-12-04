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


def test_preview_shows_both_paths_and_reading(fixtures_present):
    body = client.get("/preview/slo", params={"dataset": "B"}).json()
    assert body["slo_metric"]["eligible_errors"] == body["slo"]["eligible_errors"] == 181
    assert body["evidence_gaps"] == []
    assert body["labels"]["reading"] == "legacy"


def test_preview_includes_blast_severity_and_triggers(fixtures_present):
    body = client.get("/preview/slo", params={"dataset": "corrected/E"}).json()
    assert body["severity"]["level"] == "SEV-2"
    assert "payments-api-7d9f8c6b5-x4k2p" in body["blast"]["pods"]["named"]
    assert body["triggers"] and body["triggers"][0]["kind"] == "pod"


def test_preview_config_override_recomputes(fixtures_present):
    body = client.get("/preview/slo", params={"dataset": "corrected/B", "disable": "canary-route"}).json()
    assert body["slo"]["eligible_errors"] == 4260  # canary failures count again
    assert body["config"]["disabled_exclusions"] == ["canary-route"]
    assert client.get("/preview/slo", params={"disable": "nope"}).status_code == 422


def test_preview_counters_n(fixtures_present):
    body = client.get("/preview/counters", params={"dataset": "advanced/N"}).json()
    assert body["severity"]["level"] == "SEV-2"
    assert {t["kind"] for t in body["triggers"]} >= {"latency", "merchant"}
    assert body["availability"]["timeline"] and body["gaps"][0]["from_point"] == 3920


def test_datasets_and_unknown_fixture_set(fixtures_present):
    body = client.get("/datasets").json()
    assert "corrected/A" in body["datasets"] and "advanced/variants/http2" in body["datasets"]
    assert client.get("/datasets", params={"fixtures": "../etc"}).status_code == 404


def test_export_rules_endpoint():
    r = client.get("/export/rules", params={"kind": "openslo"})
    assert r.status_code == 200 and "openslo/v1" in r.text


def test_evidence_matrix_lists_runs():
    assert "runs" in client.get("/evidence-matrix").json()
