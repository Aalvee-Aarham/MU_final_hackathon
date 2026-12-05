"""Blameless postmortem draft built from the event log only (roadmap #7, .claude/skills/sre-postmortem-templates).

Drives a real incident through the command service and worker (in-memory store), then renders the draft. Every fact
comes from recorded events; anything the log cannot support is `[TBD]` and listed under open questions."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient
from support import worker_env as we

from ops.application import postmortem
from ops.entrypoints import bootstrap
from ops.entrypoints.api import app

SRE = {"X-Demo-User": "sre.rahim", "X-Demo-Role": "sre"}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


@pytest.fixture
def env(tmp_path):
    return we.make(tmp_path)


def resolved(env) -> str:
    iid = env.open("corrected/A", "a41f9c2")
    env.clock.advance(seconds=120)
    env.plan_and_execute(iid)
    env.worker().drain()
    env.clock.advance(seconds=300)
    env.d({"type": "close", "incident_id": iid, "rationale": "recovered and held (simulated)"})
    return iid


def draft(env, iid: str) -> str:
    return postmortem.render(env.doc(iid), env.store.events(f"incident:{iid}"), owner="TEAM-PAYMENTS")


def section(md: str, heading: str) -> str:
    return md.split(heading, 1)[1].split("\n## ", 1)[0]


def test_resolved_incident_fills_every_template_section(env, fixtures_present):
    iid = resolved(env)
    md = draft(env, iid)
    assert md.startswith(f"# Postmortem: {iid}")
    assert "DRAFT" in md and "**Severity:** SEV-1" in md
    for h in (
        "## 1. Summary",
        "## 2. Impact",
        "## 3. Timeline",
        "## 4. Root cause",
        "## 5. What went well",
        "## 6. Where did we get lucky",
        "## 7. Action items",
        "## Open questions",
    ):
        assert h in md, h
    impact = section(md, "## 2. Impact")
    # Times come from the incident's decision clock: confirm 02:05, verified 02:07, closed 02:12 (+06:00).
    assert "TTA (detection → first human decision):** 0 min" in impact
    assert "TTM (detection → verified recovery):** 2 min" in impact
    assert "Duration (detection → human closure):** 7 min" in impact
    assert "TTD (cause change synced → detection):** 9 min" in impact  # synced 01:56, detected 02:05
    assert "Observed window:** 2026-12-02T20:00:00Z → 2026-12-02T20:05:00Z" in impact  # UTC, like the timeline


def test_root_cause_and_timeline_come_from_the_record(env, fixtures_present):
    md = draft(env, resolved(env))
    cause = section(md, "## 4. Root cause")
    assert "config_capacity_limit" in cause and "DestinationRule/ledger-service" in cause
    assert "trafficPolicy.connectionPool.tcp.maxConnections: 200 → 20" in cause
    timeline = section(md, "## 3. Timeline")
    rows = [r for r in timeline.splitlines() if r.startswith("| 20")]
    utc = [r.split("|")[1].strip() for r in rows]
    assert utc == sorted(utc) and len(rows) >= 8
    assert "2026-12-02T19:56:00Z" in timeline and "01:56:00 BST" in timeline  # change synced, UTC and BST
    assert any("recovery_verified" in r for r in rows) and any("incident_resolved" in r for r in rows)


def test_draft_is_blameless_and_every_tbd_is_an_open_question(env, fixtures_present):
    md = draft(env, resolved(env))
    assert EMAIL.findall(md) == []  # the change author's address is in guard reasons; never in the draft
    items = section(md, "## 7. Action items")
    assert "TEAM-PAYMENTS" in items and "[TBD]" in items
    open_q = section(md, "## Open questions")
    assert "due date" in open_q and "ticket" in open_q
    assert "Five whys" in open_q


def test_unresolved_incident_says_so_and_never_reports_zero_for_unknown(env, fixtures_present):
    iid = env.open("corrected/A", "a41f9c2")  # confirmed, never executed or closed
    md = draft(env, iid)
    assert "not resolved" in md.split("## 1. Summary")[0]
    impact = section(md, "## 2. Impact")
    assert "TTM (detection → verified recovery):** unknown" in impact
    assert "Duration (detection → human closure):** unknown" in impact
    assert "not resolved" in section(md, "## Open questions")


def test_possible_second_fault_is_an_open_question_and_never_hidden(env, fixtures_present):
    iid = resolved(env)
    cov = {
        "status": "possible_second_fault",
        "unexplained": ["kyc-service"],
        "note": "kyc-service show failures that a fault in ledger-service cannot explain",
    }
    md = postmortem.render(env.doc(iid), env.store.events(f"incident:{iid}"), owner="T", coverage=cov)
    assert "Possible second fault" in section(md, "## 4. Root cause")
    assert "kyc-service" in section(md, "## Open questions")
    ok = {"status": "explained", "unexplained": [], "note": "every failing service is reachable from ledger-service"}
    md2 = postmortem.render(env.doc(iid), env.store.events(f"incident:{iid}"), owner="T", coverage=ok)
    assert "Possible second fault" not in md2 and "reachable from ledger-service" in md2


def test_http_returns_markdown_and_404_for_unknown(env, fixtures_present):
    iid = resolved(env)
    bootstrap.override(env.svc)
    try:
        client = TestClient(app)
        r = client.get(f"/incidents/{iid}/postmortem", headers=SRE)
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("text/markdown")
        assert r.text.startswith(f"# Postmortem: {iid}") and "TEAM-PAYMENTS" in r.text  # owner from topology
        assert client.get("/incidents/INC-nope/postmortem", headers=SRE).status_code == 404
        assert client.get(f"/incidents/{iid}/postmortem").status_code in (401, 403)  # no demo identity
    finally:
        bootstrap.override(None)
