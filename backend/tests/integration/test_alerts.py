"""R13 alerts (stream 3B §9): each alert really fires and clears, with history, one firing row even when two
evaluators race, and idempotent notifications."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from support.memory_store import MemoryStore

from ops.adapters.clock import FixedClock
from ops.adapters.notify import StoreInbox
from ops.application.alerts import AlertService


@pytest.fixture
def parts():
    clock = FixedClock(datetime(2026, 12, 4, 4, 0, tzinfo=UTC))
    store = MemoryStore(clock)
    return store, clock, AlertService(store, clock, "api-1"), AlertService(store, clock, "api-2")


def beat(store, clock):
    with store.transaction() as tx:
        tx.beat("worker", "worker-1", clock.now())


def test_dead_man_fires_when_the_worker_never_beat_and_clears_after_two_healthy_checks(parts):
    store, clock, api1, api2 = parts
    assert api1.watchdog()["firing"] is True  # no heartbeat at all: the worker is dead or never started
    assert api2.watchdog()["firing"] is True
    assert [a["state"] for a in store.data["alerts"]] == ["firing"]  # two watchdogs, one row
    beat(store, clock)
    api1.watchdog()
    assert store.data["alerts"][0]["state"] == "firing"  # one healthy check is not enough (no flapping)
    api2.watchdog()
    assert store.data["alerts"][0]["state"] == "cleared"
    types = [e["type"] for e in store.events("platform:alerts")]
    assert types == ["alert_fired", "alert_cleared"]
    assert sorted(store.data["notifications"]) == [
        "alert:worker_stall:1:alert_cleared",
        "alert:worker_stall:1:alert_fired",
    ]


def test_stale_heartbeat_and_old_queue_fire(parts):
    store, clock, api1, _ = parts
    beat(store, clock)
    clock.advance(seconds=31)
    assert api1.watchdog()["stalled"] is True
    beat(store, clock)
    api1.watchdog(), api1.watchdog()
    assert store.data["alerts"][-1]["state"] == "cleared"
    with store.transaction() as tx:  # a queued row nobody claims
        tx.append(
            "s:1",
            0,
            [
                {
                    "event_id": "e1",
                    "type": "x",
                    "actor": "t",
                    "role": "system",
                    "occurred_at": clock.now().isoformat(),
                    "payload": {},
                }
            ],
            [{"event_id": "e1", "kind": "execute_action", "payload": {}}],
        )
    clock.advance(seconds=61)
    beat(store, clock)
    out = api1.watchdog()
    assert out["stalled"] is True and out["oldest_pending_age_s"] == 61
    assert len(store.data["alerts"]) == 2 and store.data["alerts"][-1]["state"] == "firing"


def windows(error_fraction, n=5):
    return [{"total": 6000, "good": round(6000 * (1 - error_fraction)), "provenance": "simulated"}] * n


def test_page_burn_fires_and_clears(parts):
    store, _, api1, _ = parts
    assert api1.evaluate_burn("I", windows(0.142), 0.999) == pytest.approx(142, rel=0.01)
    assert store.data["alerts"][0]["name"] == "slo_page_burn" and store.data["alerts"][0]["state"] == "firing"
    api1.evaluate_burn("I", windows(0.0), 0.999)
    api1.evaluate_burn("I", windows(0.0), 0.999)
    assert store.data["alerts"][0]["state"] == "cleared"
    assert api1.evaluate_burn("I", [], 0.999) is None  # no data is not a healthy reading


def test_notifications_are_idempotent(parts):
    store, clock, _, _ = parts
    inbox = StoreInbox(store, clock)
    inbox.publish({"msg": "escalated"}, "k1")
    inbox.publish({"msg": "escalated again"}, "k1")
    assert store.data["notifications"]["k1"]["payload"] == {"msg": "escalated"}
