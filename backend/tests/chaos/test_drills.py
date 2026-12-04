"""In-process chaos drills (stream 3B §12): the real command service, worker, plant and alert code over the shared
store port, with the failure injected at the process boundary. Each drill writes an evidence manifest."""

from __future__ import annotations

import threading
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from support import worker_env as we

from ops.domain.errors import DomainError
from ops.entrypoints import bootstrap


class KilledWorker(BaseException):
    """The process dies: not an Exception, so nothing in the worker can catch or record it."""


@pytest.fixture
def env(tmp_path):
    return we.make(tmp_path)


def ledger(env):
    row = env.store.data["control"].get("plant:ledger")
    return row["value"] if row else {}


def events(env, iid):
    return [e["event_id"] for e in env.store.events(f"incident:{iid}")]


def test_worker_before_dispatch(env, manifest, fixtures_present):
    manifest.fixture, manifest.adapters = "corrected/A", {"remediation": "simulated plant", "store": "memory port"}
    manifest.expected = {"effects": 1, "receipt": "applied", "attempts": 2}
    iid = env.open("corrected/A", "a41f9c2")
    env.plan_and_execute(iid)
    w1 = env.worker("worker-1")
    w1.drain(limit=1)
    real = env.svc.plant.apply
    env.svc.plant.apply = lambda command, key: (_ for _ in ()).throw(KilledWorker())
    manifest.step("worker-1 claims execute_action and dies before the effect")
    with pytest.raises(KilledWorker):
        w1.run_once()
    env.svc.plant.apply = real
    env.clock.advance(seconds=31)
    manifest.step("lease expires (30 s); worker-2 reclaims, inspects (nothing applied), re-checks guards, applies")
    r = env.worker("worker-2").run_once()
    row = next(r for r in env.store.data["outbox"] if r["kind"] == "execute_action")
    manifest.observed = {"effects": len(ledger(env)), "receipt": r["outcome"], "attempts": row["attempts"]}
    manifest.event_ids = events(env, iid)
    assert manifest.observed == manifest.expected


def test_worker_after_dispatch(env, manifest, fixtures_present):
    manifest.fixture, manifest.adapters = "corrected/A", {"remediation": "simulated plant", "store": "memory port"}
    manifest.expected = {"effects": 1, "finalized_by_inspection": True, "action_executed_events": 1}
    iid = env.open("corrected/A", "a41f9c2")
    env.plan_and_execute(iid)
    w1 = env.worker("worker-1")
    w1.drain(limit=1)
    real = w1._record
    w1._record = lambda *a, **k: (_ for _ in ()).throw(KilledWorker())
    manifest.step("worker-1 applies the effect and dies before recording the receipt")
    with pytest.raises(KilledWorker):
        w1.run_once()
    w1._record = real
    env.clock.advance(seconds=31)
    manifest.step("worker-2 reclaims; inspect finds the receipt by idempotency key; finalises without re-applying")
    r = env.worker("worker-2").run_once()
    manifest.observed = {
        "effects": len(ledger(env)),
        "finalized_by_inspection": r.get("finalized"),
        "action_executed_events": env.types(iid).count("action_executed"),
    }
    manifest.event_ids = events(env, iid)
    assert manifest.observed == manifest.expected


def test_kill_switch_mid_run(env, manifest, fixtures_present):
    manifest.fixture, manifest.adapters = "corrected/G", {"git": "local bare repo", "controller": "simulated"}
    manifest.expected = {"merged": False, "status": "ESCALATED", "refusal_recorded": True}
    iid = env.open("corrected/G", "a41f9c2")
    env.plan_and_execute(iid, rung="open_revert_pr")
    env.worker().drain()
    action_id = list(env.doc(iid)["executions"])[-1]
    saga = env.doc(iid)["sagas"][action_id]
    env.d(
        {
            "type": "review_pr",
            "incident_id": iid,
            "action_id": action_id,
            "decision": "approve",
            "diff_digest": saga["pr"]["diff_digest"],
            "rationale": "ok",
        },
        we.PLAT,
    )
    manifest.step("PR approved; kill switch turned on before the worker merges")
    env.d({"type": "set_kill_switch", "on": True, "rationale": "chaos drill"})
    env.worker().drain()
    doc = env.doc(iid)
    steps = [s["step"] for s in doc["sagas"][action_id]["steps"]]
    manifest.observed = {
        "merged": "merge" in steps,
        "status": doc["status"],
        "refusal_recorded": doc["escalation"]["reason"].startswith("kill switch"),
    }
    manifest.event_ids = events(env, iid)
    assert manifest.observed == manifest.expected


class DownStore:
    """The shared store is unreachable: every transaction fails like the PostgreSQL adapter does."""

    def __init__(self, real):
        self.real = real

    @contextmanager
    def transaction(self):
        raise DomainError(
            "DEGRADED_DEPENDENCY", "the shared store is unavailable; actions fail closed", "OperationalError"
        )
        yield

    def ready(self):
        return {"ready": False, "reason": "store down", "migrations": []}

    def __getattr__(self, name):
        def down(*a, **k):
            raise DomainError("DEGRADED_DEPENDENCY", "the shared store is unavailable; actions fail closed")

        return down


def test_db_down(env, manifest, fixtures_present):
    manifest.adapters = {"store": "unreachable (injected)"}
    manifest.expected = {"execute": "DEGRADED_DEPENDENCY", "readyz": 503, "status_read_only": True, "worker_effects": 0}
    iid = env.open("corrected/A", "a41f9c2")
    p = env.d({"type": "propose_plan", "incident_id": iid}).body
    env.d({"type": "approve", "incident_id": iid, "plan_digest": p["digest"], "rationale": "ok"}, we.PLAT)
    down = bootstrap.build(DownStore(env.store), env.clock, we.POLICY)
    manifest.step("store down: an approved execute is attempted through the API and the worker polls")
    with pytest.raises(DomainError) as e:
        down.commands.dispatch(
            {
                "type": "execute",
                "incident_id": iid,
                "plan_id": p["plan_id"],
                "action_id": p["guard_results"][0]["action_id"],
                "idempotency_key": "K",
            },
            we.SRE,
        )
    worker = bootstrap.build_worker(down, "worker-x", git_root=env.git_root)
    with pytest.raises(DomainError):
        worker.run_once()
    bootstrap.override(down)
    try:
        client = TestClient(__import__("ops.entrypoints.api", fromlist=["app"]).app)
        ready = client.get("/readyz").status_code
        status = client.get("/platform/status").json()
    finally:
        bootstrap.override(None)
    manifest.observed = {
        "execute": e.value.code,
        "readyz": ready,
        "status_read_only": status["read_only"],
        "worker_effects": len(ledger(env)),
    }
    assert manifest.observed == manifest.expected


def test_same_key_on_two_apis_one_effect(env, manifest, fixtures_present):
    manifest.fixture = "corrected/A"
    manifest.expected = {"http": [200, 202], "outbox_rows": 1, "effects": 1, "audit_rows": 2}
    iid = env.open("corrected/A", "a41f9c2")
    p = env.d({"type": "propose_plan", "incident_id": iid}).body
    env.d({"type": "approve", "incident_id": iid, "plan_digest": p["digest"], "rationale": "ok"}, we.PLAT)
    api1, api2 = (bootstrap.build(env.store, env.clock, we.POLICY) for _ in range(2))
    barrier, codes = threading.Barrier(2), []
    cmd = {
        "type": "execute",
        "incident_id": iid,
        "plan_id": p["plan_id"],
        "action_id": p["guard_results"][0]["action_id"],
        "idempotency_key": "K-race",
    }

    def hit(svc):
        barrier.wait()
        codes.append(svc.commands.dispatch(dict(cmd), we.SRE).status_code)

    manifest.step("api-1 and api-2 receive the same Idempotency-Key at the same time")
    threads = [threading.Thread(target=hit, args=(s,)) for s in (api1, api2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    env.worker().drain()
    t = env.types(iid)
    manifest.observed = {
        "http": sorted(codes),
        "outbox_rows": sum(r["kind"] == "execute_action" for r in env.store.data["outbox"]),
        "effects": len(ledger(env)),
        "audit_rows": t.count("action_accepted") + t.count("action_replayed"),
    }
    manifest.limitations = [
        (
            "two API service instances in one process over the store port; the PostgreSQL row-lock "
            "version runs in tests/integration/test_postgres_store.py (needs DATABASE_URL)"
        )
    ]
    assert manifest.observed == manifest.expected
