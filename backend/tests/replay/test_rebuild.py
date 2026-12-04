"""Projection rebuild (R5 replay): folding the event log again yields exactly the stored read models, for every
lifecycle path the command tests exercise, and is deterministic. Runs on the in-memory store double; the same check
runs against PostgreSQL with `python -m ops.entrypoints.cli rebuild --verify`."""

from __future__ import annotations

from datetime import UTC, datetime

from support import fixture_facts as ff
from support.memory_store import MemoryStore

from ops.adapters import policy_config
from ops.adapters.clock import FixedClock
from ops.application import projections
from ops.domain.capabilities import Actor
from ops.entrypoints import bootstrap

SYS, AGENT, SRE, PLAT = (
    Actor("pipeline", "system"),
    Actor("agent", "agent"),
    Actor("sre.rahim", "sre"),
    Actor("platform.nadia", "platform"),
)


def _drive(svc, name: str, commit: str, path: str) -> None:
    d = svc.commands.dispatch
    iid = d(ff.open_command(ff.compact_doc(name)), SYS).body["incident_id"]
    c = ff.compact_cause(name, commit)
    d({"type": "propose_attribution", "incident_id": iid, "decision": "propose", "candidates": [c]}, AGENT)
    d(
        {
            "type": "review_attribution",
            "incident_id": iid,
            "decision": "confirm",
            "candidate_id": "C1",
            "rationale": "fits",
        },
        SRE,
    )
    p = d({"type": "propose_plan", "incident_id": iid, "rung": "open_revert_pr" if path == "pr" else None}, SRE).body
    if path == "escalate":
        d({"type": "escalate", "incident_id": iid, "reason": "drill"}, SRE)
        return
    if p["combined"] == "AWAITING_APPROVAL":
        d({"type": "approve", "incident_id": iid, "plan_digest": p["digest"], "rationale": "ok"}, PLAT)
    action = p["guard_results"][0]["action_id"]
    d(
        {
            "type": "execute",
            "incident_id": iid,
            "plan_id": p["plan_id"],
            "action_id": action,
            "idempotency_key": f"{iid}-k",
        },
        SRE,
    )
    d(
        {
            "type": "execute",
            "incident_id": iid,
            "plan_id": p["plan_id"],
            "action_id": action,
            "idempotency_key": f"{iid}-k",
        },
        SRE,
    )  # a replay is part of the history too
    d({"type": "record_execution", "incident_id": iid, "action_id": action, "outcome": "applied", "receipt": {}}, SYS)
    d(
        {
            "type": "record_verification",
            "incident_id": iid,
            "cause_removed": True,
            "symptom_resolved": True,
            "hold": True,
            "provenance": "simulated",
            "evidence": [],
            "budget": {},
        },
        SYS,
    )
    d({"type": "close", "incident_id": iid, "rationale": "held"}, SRE)
    if path == "reopen":
        d({"type": "reopen", "incident_id": iid, "reason": "regressed"}, SRE)


def test_rebuild_reproduces_every_projection(fixtures_present):
    store = MemoryStore()
    svc = bootstrap.build(store, FixedClock(datetime(2026, 12, 4, 4, 0, tzinfo=UTC)), policy_config.load())
    for name, commit, path in (
        ("corrected/A", "a41f9c2", "close"),
        ("corrected/A", "a41f9c2", "reopen"),
        ("corrected/F", "f3e8d21", "escalate"),
        ("corrected/G", "a41f9c2", "pr"),
    ):
        _drive(svc, name, commit, path)
    report = projections.verify(store)
    assert report["equal"] is True and report["incidents"] == 4
    assert report["missing_projection"] == [] and report["orphan_projection"] == []
    first = projections.rebuild_rows(store.all_events())
    assert projections.checksum(first) == projections.checksum(projections.rebuild_rows(store.all_events()))
    statuses = sorted(r["status"] for r in first)
    assert statuses == ["ATTRIBUTING", "ESCALATED", "RESOLVED", "RESOLVED"]


def test_a_missing_projection_is_reported(fixtures_present):
    store = MemoryStore()
    svc = bootstrap.build(store, FixedClock(datetime(2026, 12, 4, 4, 0, tzinfo=UTC)), policy_config.load())
    iid = svc.commands.dispatch(ff.open_command(ff.compact_doc("corrected/A")), SYS).body["incident_id"]
    del store.data["views"][iid]
    report = projections.verify(store)
    assert report["equal"] is False and report["missing_projection"] == [iid]


def test_refresh_rewrites_only_stale_projections_from_the_events(fixtures_present):
    store = MemoryStore()
    svc = bootstrap.build(store, FixedClock(datetime(2026, 12, 4, 4, 0, tzinfo=UTC)), policy_config.load())
    _drive(svc, "corrected/A", "a41f9c2", "close")
    _drive(svc, "corrected/F", "f3e8d21", "escalate")
    stale, fresh = sorted(store.data["views"])
    events_before = list(store.all_events())
    # a projection written by an older fold: a field the current fold adds is missing
    with store.transaction() as tx:
        row = store.data["views"][stale]
        doc = {k: v for k, v in row["doc"].items() if k != "evidence"}
        tx.save_projection(stale, row["status"], row["severity"], doc, row["last_seq"])
    assert projections.verify(store)["equal"] is False
    assert projections.refresh(store) == [stale]
    assert projections.verify(store)["equal"] is True
    assert list(store.all_events()) == events_before  # the log is never touched
    assert projections.refresh(store) == []  # idempotent
    assert fresh in store.data["views"]
