"""PostgresStore against a real PostgreSQL (R4/R5 durability, D14 idempotency, outbox atomicity).

Skipped unless DATABASE_URL points at a disposable database:
    DATABASE_URL=postgresql://ops:ops@localhost:5432/ops_test uv run pytest tests/integration -q
Each test truncates the tables it uses; never point this at a database whose data you need."""

from __future__ import annotations

import os
import threading
from datetime import UTC, datetime

import pytest
from support import fixture_facts as ff

from ops.adapters import policy_config
from ops.adapters.clock import FixedClock
from ops.application import projections
from ops.domain.capabilities import Actor
from ops.domain.errors import ConcurrencyConflict
from ops.entrypoints import bootstrap

URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="DATABASE_URL not set: PostgreSQL integration coverage is BLOCKED")
POLICY = policy_config.load()
TABLES = "events, outbox, idempotency, runs, request_rows, incident_view, corrections, control, action_quota"


@pytest.fixture
def store():
    from ops.adapters.store.postgres import PostgresStore

    s = PostgresStore(URL)
    s.migrate()
    with s.transaction() as tx:
        tx.conn.execute(f"TRUNCATE {TABLES}")
    return s


@pytest.fixture
def svc(store):
    return bootstrap.build(store, FixedClock(datetime(2026, 12, 4, 4, 0, tzinfo=UTC)), POLICY)


def ev(n: int) -> dict:
    return {
        "event_id": f"00000000-0000-0000-0000-{n:012d}",
        "type": "incident_detected",
        "actor": "t",
        "role": "system",
        "occurred_at": "2026-12-03T02:05:00+06:00",
        "payload": {"to": "DETECTED"},
    }


def test_migrate_is_idempotent_and_ready(store):
    assert store.migrate() == []
    assert store.ready()["ready"] is True


def test_append_is_atomic_with_its_outbox_row(store):
    with store.transaction() as tx:
        assert tx.append("s:1", 0, [ev(1)], [{"event_id": ev(1)["event_id"], "kind": "k", "payload": {}}]) == 1
    with pytest.raises(RuntimeError), store.transaction() as tx:
        tx.append("s:1", 1, [ev(2)], [{"event_id": ev(2)["event_id"], "kind": "k", "payload": {}}])
        raise RuntimeError("crash before commit")
    assert [e["version"] for e in store.events("s:1")] == [1]
    with store.transaction() as tx:
        assert tx.conn.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 1


def test_stale_expected_version_conflicts(store):
    with store.transaction() as tx:
        tx.append("s:2", 0, [ev(3)])
    with pytest.raises(ConcurrencyConflict), store.transaction() as tx:
        tx.append("s:2", 0, [ev(4)])


def test_corrected_a_slice_and_rebuild(svc, store, fixtures_present):
    doc = ff.compact_doc("corrected/A")
    iid = svc.commands.dispatch(ff.open_command(doc), Actor("pipeline", "system")).body["incident_id"]
    c = ff.compact_cause("corrected/A", "a41f9c2")
    svc.commands.dispatch(
        {"type": "propose_attribution", "incident_id": iid, "decision": "propose", "candidates": [c]},
        Actor("agent", "agent"),
    )
    sre, plat = Actor("sre.rahim", "sre"), Actor("platform.nadia", "platform")
    svc.commands.dispatch(
        {
            "type": "review_attribution",
            "incident_id": iid,
            "decision": "confirm",
            "candidate_id": "C1",
            "rationale": "fits",
        },
        sre,
    )
    p = svc.commands.dispatch({"type": "propose_plan", "incident_id": iid}, sre).body
    svc.commands.dispatch({"type": "approve", "incident_id": iid, "plan_digest": p["digest"], "rationale": "ok"}, plat)
    cmd = {
        "type": "execute",
        "incident_id": iid,
        "plan_id": p["plan_id"],
        "action_id": p["guard_results"][0]["action_id"],
        "idempotency_key": "PG-1",
    }

    other = bootstrap.build(store, FixedClock(datetime(2026, 12, 4, 4, 0, tzinfo=UTC)), POLICY)
    barrier, codes = threading.Barrier(2), []

    def hit(s):
        barrier.wait()
        codes.append(s.commands.dispatch(dict(cmd), sre).status_code)

    threads = [threading.Thread(target=hit, args=(s,)) for s in (svc, other)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [200, 202]
    with store.transaction() as tx:
        assert tx.conn.execute("SELECT count(*) AS n FROM outbox WHERE kind = 'execute_action'").fetchone()["n"] == 1
    assert other.queries.incident(iid)["status"] == "EXECUTING"  # visible from a second "process"
    assert projections.verify(store)["equal"] is True


def test_run_rows_are_stored(svc, fixtures_present):
    out = svc.runs.start({"source": "fixture", "dataset": "corrected/A"}, Actor("sre.rahim", "sre"))
    assert svc.queries.run(out["run_id"])["request_rows"] == out["request_rows"]
