"""Team-authored scenarios: validate -> preview -> save, then replay through the normal run path.

A dry run writes nothing. A save writes custom/<slug> outside the pinned organizer fixtures (which stay byte-identical),
and the scenario is then listed by /datasets and startable like any other. A document the pipeline cannot process is
refused with the reason, and only roles that may start replays may author them."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from support.memory_store import MemoryStore

from ops.adapters import policy_config
from ops.adapters.clock import FixedClock
from ops.adapters.fixture import compact, datasets
from ops.domain.capabilities import Actor
from ops.entrypoints import bootstrap
from ops.entrypoints.api import app

client = TestClient(app)
SRE = {"X-Demo-User": "alice.sre", "X-Demo-Role": "sre"}
OWNER = {"X-Demo-User": "nadia.owner", "X-Demo-Role": "owner"}
BASE = "corrected/A"


@pytest.fixture
def svc(monkeypatch, tmp_path, fixtures_present):
    monkeypatch.setenv("CHABAGAN_SCENARIOS", str(tmp_path))
    s = bootstrap.build(MemoryStore(), FixedClock(datetime(2026, 12, 4, 4, 0, tzinfo=UTC)), policy_config.load())
    bootstrap.override(s)
    yield s
    bootstrap.override(None)


def body(**kw):
    tpl = client.get(f"/scenarios/template?dataset={BASE}", headers=SRE).json()
    changes = tpl["changes"]
    changes[0] = {**changes[0], "current_value": "40", "author": "someone.else@example", "message": "hand edit"}
    return {"slug": "pool-shrink", "title": "Ledger pool shrunk by hand", "base": BASE, "changes": changes, **kw}


def test_dry_run_previews_and_writes_nothing(svc, tmp_path):
    r = client.post("/scenarios", json=body(), headers=SRE)
    assert r.status_code == 200, r.text
    p = r.json()["preview"]
    assert p["kind"] == "part1" and p["slo"]["requests"] > 0 and p["counts"]["changes"] >= 1
    assert p["severity"]["level"] and isinstance(p["candidates"], list)
    assert list(tmp_path.iterdir()) == []


def test_save_then_replay_like_any_scenario(svc, tmp_path):
    official = datasets.path_for(BASE)
    before = hashlib.sha256(official.read_bytes()).hexdigest()
    r = client.post("/scenarios", json=body(dry_run=False, description="lowered outside review"), headers=SRE)
    assert r.json()["saved"] is True and r.json()["name"] == "custom/pool-shrink"
    assert hashlib.sha256(official.read_bytes()).hexdigest() == before  # official fixtures never written
    d = client.get("/datasets", headers=SRE).json()
    assert "custom/pool-shrink" in d["datasets"] and d["titles"]["custom/pool-shrink"] == "Ledger pool shrunk by hand"
    ds = compact.load("custom/pool-shrink")
    assert ds.reading == "corrected" and ds.doc["config_revisions"][0]["current_value"] == "40"
    run = svc.runs.start({"source": "fixture", "dataset": "custom/pool-shrink"}, Actor("alice.sre", "sre"))
    assert run["run_id"]
    assert client.post("/scenarios", json=body(dry_run=False), headers=SRE).status_code == 422  # no silent overwrite
    assert client.delete("/scenarios/custom/pool-shrink", headers=SRE).status_code == 200
    assert "custom/pool-shrink" not in client.get("/datasets", headers=SRE).json()["datasets"]


@pytest.mark.parametrize(
    ("patch", "why"),
    [
        ({"slug": "Bad Name!"}, "bad scenario name"),
        ({"base": None, "doc": {"title": "x"}}, "not a scenario document"),
        (
            {"base": None, "doc": {"window": {}, "context": {}, "request_observations": {"columns": [], "rows": []}}},
            "cannot process",
        ),
        ({"base": None}, "choose a base"),
    ],
)
def test_refusals_say_why(svc, patch, why):
    r = client.post("/scenarios", json={**body(), **patch}, headers=SRE)
    assert r.status_code == 422 and why in (r.json()["message"] + r.json().get("detail", ""))


def test_only_replay_roles_author_scenarios(svc):
    assert client.post("/scenarios", json=body(), headers=OWNER).status_code == 403
