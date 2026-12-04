"""Worker end to end (stream 3B §5, §7, §10; R5, R6, R12): outbox claim/lease, inspect-before-apply, guard re-check,
receipts, verification on simulated post-action windows, and crash recovery without a second effect.

Runs the real command service and worker against the in-memory store double through the store port; the same code
runs on PostgreSQL in the stack (tests/chaos)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from support import fixture_facts as ff
from support import worker_env as we

from ops.adapters.remediation.plant import model
from ops.domain.errors import DomainError


@pytest.fixture
def env(tmp_path):
    return we.make(tmp_path)


def outbox(env, kind):
    return [r for r in env.store.data["outbox"] if r["kind"] == kind]


def test_corrected_a_executes_once_verifies_and_closes(env, fixtures_present):
    iid = env.open("corrected/A", "a41f9c2")
    env.plan_and_execute(iid)
    done = env.worker().drain()
    assert [r["kind"] for r in done] == ["run_pipeline", "execute_action", "verify_action"]
    doc = env.doc(iid)
    assert doc["status"] == "VERIFYING"  # verified, waiting for the human closure
    ver = doc["verification"]
    assert (ver["cause_removed"], ver["symptom_resolved"], ver["hold"], ver["provenance"]) == (
        True,
        True,
        True,
        "simulated",
    )
    assert ver["evidence"][0]["label"].startswith("SIMULATED")
    receipt = doc["executions"][next(iter(doc["executions"]))]["receipt"]
    assert receipt["before"] == {model.MAX_CONNECTIONS: "20", model.MAX_PENDING: "10"}
    assert receipt["after"] == {model.MAX_CONNECTIONS: "200", model.MAX_PENDING: "1024"}
    env.d({"type": "close", "incident_id": iid, "rationale": "recovered and held (simulated)"})
    assert env.doc(iid)["status"] == "RESOLVED"
    assert len(env.store.data["notifications"]) == 0  # no alert fired on a clean recovery


def test_plant_calibration_comes_from_the_stored_run(env, fixtures_present):
    iid = env.open("corrected/A", "a41f9c2")
    env.plan_and_execute(iid)
    env.worker().drain()
    cal = env.svc.plant.snapshot(iid)["calibration"]
    assert cal["observed_error_fraction"] == pytest.approx(4260 / 30000)
    assert cal["capacity_current"] == 30 and cal["predicted_previous_reject"] == 0.0


def test_corrected_h_restoring_zero_escalates_without_a_retry_loop(env, fixtures_present):
    iid = env.open("corrected/H", "b7a6c90")
    env.plan_and_execute(iid)
    env.worker().drain()
    doc = env.doc(iid)
    assert doc["status"] == "ESCALATED"
    last = doc["verifications"][-1]
    assert last["route"] == "escalate" and "UH" in last["route_reason"]
    assert last["symptom_resolved"] is False and last["cause_removed"] is True
    assert env.types(iid).count("action_executed") == 1


def m_post_revert_stats() -> dict:
    """Post-revert error statistics measured from scenario M's own counters (the cause was already reverted at
    01:50 and the overload persisted): the data, not a label, makes the plant metastable."""
    m = ff.advanced_doc("scenario-M.json")
    ok = next(
        c["values"]
        for c in m["counters"]
        if c["name"] == "istio_requests_total"
        and c["labels"]
        == {
            "reporter": "destination",
            "destination_service": "payments-api",
            "response_code": "200",
            "response_flags": "-",
        }
    )
    bad = [
        c["values"]
        for c in m["counters"]
        if c["name"] == "istio_requests_total"
        and c["labels"].get("reporter") == "source"
        and c["labels"].get("response_code") == "503"
    ]
    a, b = 4305, m["window"]["points"] - 1  # 01:50 revert -> end of window, 1-minute points
    d_ok, d_bad = ok[b] - ok[a], sum(s[b] - s[a] for s in bad)
    return {"total": d_ok + d_bad, "errors": d_bad, "max_attempt": 1, "seconds": (b - a) * 60}


def test_m_shaped_overload_replans_as_held_load_shed_then_escalates(env, fixtures_present):
    iid = env.open("corrected/A", "a41f9c2")
    state = env.svc.commands.state(iid)
    ctx = env.worker().plant_context(state)
    env.svc.plant.prepare(
        {
            **ctx,
            "stats": m_post_revert_stats(),
            "observed_config": {model.MAX_CONNECTIONS: "200", model.MAX_PENDING: "1024"},
        }
    )
    env.plan_and_execute(iid)
    env.worker().drain()
    doc = env.doc(iid)
    assert doc["status"] == "PLANNING"
    assert doc["verifications"][-1]["route"] == "replan_load_shed"
    shed = env.d({"type": "propose_plan", "incident_id": iid}).body
    plan = env.doc(iid)["plan"]
    assert plan["actions"][0]["rung"] == "circuit_break" and plan["mechanism"] == "retry_storm"
    assert shed["status"] == "AWAITING_APPROVAL"  # held: a human approves the load shed (no second revert)
    rungs = []
    for n in range(env.svc.policy.max_replans + 1):
        if env.doc(iid)["status"] not in ("PLANNING", "AWAITING_APPROVAL"):
            break
        env.plan_and_execute(iid, key=f"K-shed-{n}")
        rungs.append(env.doc(iid)["plan"]["actions"][0]["rung"])
        env.clock.advance(seconds=31)
        env.worker().drain()
    assert set(rungs) == {"circuit_break"} and env.doc(iid)["status"] == "ESCALATED"


def test_kill_switch_between_accept_and_effect_refuses(env, fixtures_present):
    iid = env.open("corrected/A", "a41f9c2")
    env.plan_and_execute(iid)
    env.d({"type": "set_kill_switch", "on": True, "rationale": "drill"})
    env.worker().drain()
    doc = env.doc(iid)
    assert doc["status"] == "ESCALATED"
    assert env.svc.plant.snapshot(iid) is None or not env.svc.plant.snapshot(iid)["ledger"]
    ex = next(iter(doc["executions"].values()))
    assert ex["status"] == "refused" and ex["receipt"]["guard"] == "kill_switch"


class KilledWorker(BaseException):
    """Simulates the process dying: not an Exception, so the worker cannot catch or record it."""


def test_crash_after_effect_before_receipt_finalises_without_a_second_effect(env, fixtures_present):
    iid = env.open("corrected/A", "a41f9c2")
    env.plan_and_execute(iid)
    w1 = env.worker("worker-1")
    w1.drain(limit=1)  # run_pipeline
    real = env.svc.commands.dispatch

    def die_on_receipt(cmd, actor):
        if cmd["type"] == "record_execution":
            raise KilledWorker
        return real(cmd, actor)

    w1.commands = type(
        "C",
        (),
        {
            "dispatch": staticmethod(die_on_receipt),
            "state": env.svc.commands.state,
            "recheck": env.svc.commands.recheck,
            "store": env.store,
        },
    )()
    with pytest.raises(KilledWorker):
        w1.run_once()
    assert env.svc.plant.inspect(iid, "K-1") is not None  # the effect happened
    assert next(iter(env.doc(iid)["executions"].values()))["status"] == "queued"  # but no receipt yet
    w2 = env.worker("worker-2")
    assert w2.run_once() is None  # the lease is still held by the dead worker
    env.clock.advance(seconds=31)  # lease expires
    r = w2.run_once()
    assert r["kind"] == "execute_action" and r["finalized"] is True
    ledger = env.store.data["control"]["plant:ledger"]["value"]
    assert list(ledger) == [f"{iid}/K-1"]  # exactly one effect
    ex = next(iter(env.doc(iid)["executions"].values()))
    assert ex["status"] == "applied" and ex["receipt"]["finalized_by_inspection"] is True


def test_crash_before_effect_is_applied_once_by_the_next_claim(env, fixtures_present):
    iid = env.open("corrected/A", "a41f9c2")
    env.plan_and_execute(iid)
    w1 = env.worker("worker-1")
    w1.drain(limit=1)
    original = env.svc.plant.apply

    def die_before_apply(command, key):
        raise KilledWorker

    env.svc.plant.apply = die_before_apply
    with pytest.raises(KilledWorker):
        w1.run_once()
    env.svc.plant.apply = original
    assert env.svc.plant.inspect(iid, "K-1") is None
    env.clock.advance(seconds=31)
    r = env.worker("worker-2").run_once()
    assert (r["kind"], r["outcome"]) == ("execute_action", "applied")
    assert next(iter(env.doc(iid)["executions"].values()))["status"] == "applied"
    assert [row["attempts"] for row in outbox(env, "execute_action")] == [2]


def test_stale_precondition_is_refused_not_overwritten(env, fixtures_present):
    iid = env.open("corrected/A", "a41f9c2")
    env.plan_and_execute(iid)
    state = env.svc.commands.state(iid)
    ctx = env.worker().plant_context(state)
    env.svc.plant.apply(
        {
            "incident_id": iid,
            "context": ctx,
            "action": {
                "rung": "roll_back",
                "action_id": "someone-else",
                "changes": [{"path": model.MAX_CONNECTIONS, "desired": "64"}],
            },
        },
        "human-hotfix",
    )
    env.worker().drain()
    ex = next(iter(env.doc(iid)["executions"].values()))
    assert ex["status"] == "refused" and model.MAX_CONNECTIONS in ex["receipt"]["stale_precondition"]
    assert env.svc.plant.snapshot(iid)["live"][model.MAX_CONNECTIONS] == "64"  # the human's value is kept


def test_transient_failures_retry_then_escalate_as_uncertain(env, fixtures_present):
    iid = env.open("corrected/A", "a41f9c2")
    env.plan_and_execute(iid)
    w = env.worker(max_attempts=3)
    w.drain(limit=1)

    def broken_inspect(incident_id, key):
        from ops.domain.errors import DomainError

        raise DomainError("DEGRADED_DEPENDENCY", "plant unreachable")

    env.svc.plant.inspect = broken_inspect
    statuses = []
    for _ in range(3):
        env.clock.advance(seconds=60)
        statuses.append(w.run_once()["status"])
    assert statuses == ["pending", "pending", "dead"]
    doc = env.doc(iid)
    assert doc["status"] == "ESCALATED" and next(iter(doc["executions"].values()))["status"] == "uncertain"


def test_no_calibration_data_stays_pending_and_never_resolves(env, fixtures_present):
    doc = ff.compact_doc("corrected/A")
    iid = env.d(ff.open_command(doc), we.SYS).body["incident_id"]  # no run: no stored rows to calibrate from
    c = ff.compact_cause("corrected/A", "a41f9c2")
    env.d({"type": "propose_attribution", "incident_id": iid, "decision": "propose", "candidates": [c]}, we.AGENT)
    env.d(
        {
            "type": "review_attribution",
            "incident_id": iid,
            "decision": "confirm",
            "candidate_id": "C1",
            "rationale": "ok",
        }
    )
    env.plan_and_execute(iid)
    env.worker().drain()
    env.clock.advance(seconds=31)
    env.worker().drain()
    assert env.doc(iid)["status"] == "VERIFYING"
    assert env.types(iid).count("verification_pending") == 1  # recorded once
    # an uncalibratable plant can never emit a window, so the worker stops re-checking instead of looping forever;
    # the incident is still VERIFYING (never resolved) and waits for a human
    row = outbox(env, "verify_action")[0]
    assert row["status"] == "done" and row["receipt"]["stopped"] == "plant not identifiable from this incident's data"
    assert "RESOLVED" not in [e.get("payload", {}).get("to") for e in env.svc.store.events(f"incident:{iid}")]
    assert env.svc.plant.snapshot(iid)["calibration"]["demand"] is None


def test_heartbeat_is_written(env):
    env.worker("worker-7").beat()
    assert env.store.data["heartbeats"]["worker"]["instance"] == "worker-7"


def test_outbox_rows_are_claimed_in_order_and_lease_is_exclusive(env, fixtures_present):
    a = env.open("corrected/A", "a41f9c2")
    env.plan_and_execute(a)
    with env.store.transaction() as tx:
        first = tx.claim_outbox("w1", env.clock.now(), 30)
        second = tx.claim_outbox("w2", env.clock.now(), 30)
        assert first["id"] < second["id"]
        assert tx.finish_outbox(first["id"], "w2", "done", {}) is False  # not the lease owner
        assert tx.finish_outbox(first["id"], "w1", "done", {}) is True
        assert tx.claim_outbox("w3", env.clock.now() + timedelta(seconds=1), 30) is None


def test_two_workers_process_twenty_rows_exactly_once(env):
    """Checklist 3.1: two workers race over 20 queued rows; every row is handled by exactly one worker, once."""
    import threading

    with env.store.transaction() as tx:
        for n in range(20):
            eid = f"00000000-0000-0000-0000-{n:012d}"
            tx.append(
                f"run:{n}",
                0,
                [
                    {
                        "event_id": eid,
                        "type": "run_started",
                        "actor": "t",
                        "role": "system",
                        "occurred_at": env.clock.now().isoformat(),
                        "payload": {},
                    }
                ],
                [{"event_id": eid, "kind": "run_pipeline", "payload": {"run_id": str(n)}}],
            )
    workers = [env.worker("worker-1"), env.worker("worker-2")]
    for w in workers:
        w.stages = None  # the row body is irrelevant here; only claim/lease exclusivity is under test
    barrier, handled = threading.Barrier(2), {0: [], 1: []}

    def run(i):
        barrier.wait()
        handled[i] = [r["id"] for r in workers[i].drain()]

    threads = [threading.Thread(target=run, args=(i,)) for i in (0, 1)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    ids = handled[0] + handled[1]
    assert sorted(ids) == sorted({r["id"] for r in env.store.data["outbox"]}) and len(ids) == 20
    assert all(r["status"] == "done" and r["attempts"] == 1 for r in env.store.data["outbox"])


def test_a_200_from_the_effect_is_not_recovery(env, fixtures_present):
    """Checklist 4.6: the adapter answers "ok" but the target is unchanged; verification must not pass."""
    iid = env.open("corrected/A", "a41f9c2")
    env.plan_and_execute(iid)
    before = dict(env.worker().plant_context(env.svc.commands.state(iid))["current"])
    env.svc.plant.apply = lambda command, key: {"http_status": 200, "ok": True, "idempotency_key": key}
    env.worker().drain()
    doc = env.doc(iid)
    assert env.svc.plant.snapshot(iid)["live"][model.MAX_CONNECTIONS] == before[model.MAX_CONNECTIONS]
    assert doc["verifications"] and doc["verifications"][0]["cause_removed"] is False
    assert doc["status"] != "RESOLVED"
    with pytest.raises(DomainError) as e:
        env.d({"type": "close", "incident_id": iid, "rationale": "the API said 200"})
    assert e.value.code in ("VERIFICATION_REQUIRED", "INVALID_TRANSITION")


def test_same_key_on_two_incidents_is_two_effects_never_a_borrowed_receipt(env, fixtures_present):
    """Execute keys are scoped per incident. Reusing one on a second incident must apply that incident's own action,
    not finalise it "by inspection" with the first incident's receipt (found by the issue #6 restart drill)."""
    first, second = env.open("corrected/A", "a41f9c2"), env.open("corrected/A", "a41f9c2")
    for iid in (first, second):
        env.plan_and_execute(iid, key="SAME-KEY")
        env.worker().drain()
    for iid in (first, second):
        (ex,) = env.doc(iid)["executions"].values()
        assert ex["status"] == "applied" and not ex["receipt"].get("finalized_by_inspection")
        assert ex["receipt"]["incident_id"] == iid
        assert env.svc.plant.inspect(iid, "SAME-KEY")["incident_id"] == iid
    ledger = env.store.data["control"]["plant:ledger"]["value"]
    assert sorted(ledger) == sorted([f"{first}/SAME-KEY", f"{second}/SAME-KEY"])
