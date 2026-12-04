"""Three alerts that really fire and clear (R13, plan.md §9). Each transition is one transaction: the `alerts` row
(at most one firing row per name, enforced by the database), an `alert_fired`/`alert_cleared` event on the
`platform:alerts` stream, and an idempotent notification. Two evaluators racing (two API watchdogs) produce one row.

| alert                      | fires when                                                    | clears when                     |
|----------------------------|---------------------------------------------------------------|---------------------------------|
| slo_page_burn              | 5-window burn rate >= 14.4 on post-action windows             | 2 consecutive evaluations below |
| worker_stall (dead-man)    | worker heartbeat > 30 s old, or oldest ready row > 60 s old   | beat < 10 s and queue < 30 s, 2x|
| controller_reverted_action | a controller reverted the value our action applied           | live state synced to our target |

worker_stall is evaluated by the API watchdog, not the worker, so it fires when the worker is dead (D19).
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from ops.domain.errors import ConcurrencyConflict
from ops.domain.ports import Clock, TransactionalStore

STREAM = "platform:alerts"
PAGE_BURN = 14.4  # Sloth/Google page tier: 5m/1h at 14.4x
BURN_WINDOWS = 5
HEARTBEAT_STALE_S, QUEUE_STALE_S = 30, 60
HEARTBEAT_OK_S, QUEUE_OK_S = 10, 30
CLEAR_AFTER = 2


class AlertService:
    def __init__(self, store: TransactionalStore, clock: Clock, evaluator: str = "worker") -> None:
        self.store, self.clock, self.evaluator = store, clock, evaluator

    # ---- transitions ---------------------------------------------------------------------------------------------

    def _event(self, kind: str, name: str, row_id: int, evidence: Mapping[str, Any], at: datetime) -> dict:
        return {
            "event_id": str(uuid.uuid4()),
            "type": kind,
            "actor": self.evaluator,
            "role": "system",
            "occurred_at": at.isoformat(),
            "payload": {"alert": name, "alert_id": row_id, **evidence},
        }

    def _transition(self, name: str, fire: bool, evidence: Mapping[str, Any]) -> int | None:
        at = self.clock.now()
        for _ in range(5):
            try:
                with self.store.transaction() as tx:
                    row_id = tx.fire_alert(name, at, evidence) if fire else tx.clear_alert(name, at, evidence)
                    if row_id is None:
                        return None  # already firing / not firing: nothing to record
                    kind = "alert_fired" if fire else "alert_cleared"
                    tx.append(STREAM, tx.version(STREAM), [self._event(kind, name, row_id, evidence, at)])
                    tx.notify(
                        f"alert:{name}:{row_id}:{kind}",
                        "ops-inbox",
                        {"alert": name, "state": "firing" if fire else "cleared", "evidence": dict(evidence)},
                        at,
                    )
                    return row_id
            except ConcurrencyConflict:
                continue
        return None

    def fire(self, name: str, evidence: Mapping[str, Any]) -> int | None:
        self._streak(name, reset=True)
        return self._transition(name, True, evidence)

    def ok(self, name: str, evidence: Mapping[str, Any]) -> int | None:
        """One healthy evaluation; the alert clears after CLEAR_AFTER consecutive ones."""
        if not self.firing(name):
            return None
        if self._streak(name) < CLEAR_AFTER:
            return None
        self._streak(name, reset=True)
        return self._transition(name, False, evidence)

    def firing(self, name: str) -> bool:
        with self.store.transaction() as tx:
            return any(a["name"] == name and a["state"] == "firing" for a in tx.alerts(50))

    def _streak(self, name: str, reset: bool = False) -> int:
        key = f"alertstate:{name}"
        for _ in range(5):
            try:
                with self.store.transaction() as tx:
                    row = tx.read_control(key)
                    n = 0 if reset else ((row or {}).get("value") or {}).get("ok_streak", 0) + 1
                    tx.write_control(key, {"ok_streak": n}, row["version"] if row else 0)
                    return n
            except ConcurrencyConflict:
                continue
        return 0

    # ---- evaluators ----------------------------------------------------------------------------------------------

    def watchdog(self) -> dict[str, Any]:
        """Dead-man check, run by every API instance (works when the worker is dead)."""
        now = self.clock.now()
        with self.store.transaction() as tx:
            beats = {b["component"]: b for b in tx.heartbeats()}
            queue = tx.outbox_stats(now)
        beat = beats.get("worker")
        hb_age = (now - datetime.fromisoformat(beat["beat_at"])).total_seconds() if beat else None
        q_age = queue.get("oldest_pending_age_s")
        evidence = {
            "heartbeat_age_s": hb_age,
            "oldest_pending_age_s": q_age,
            "queue": dict(queue),
            "evaluated_by": self.evaluator,
        }
        stalled = hb_age is None or hb_age > HEARTBEAT_STALE_S or (q_age is not None and q_age > QUEUE_STALE_S)
        healthy = hb_age is not None and hb_age < HEARTBEAT_OK_S and (q_age is None or q_age < QUEUE_OK_S)
        if stalled:
            self.fire("worker_stall", evidence)
        elif healthy:
            self.ok("worker_stall", evidence)
        return {**evidence, "stalled": stalled, "firing": self.firing("worker_stall")}

    def evaluate_burn(self, incident_id: str, windows: Sequence[Mapping[str, Any]], objective: float) -> float | None:
        recent = list(windows)[-BURN_WINDOWS:]
        total = sum(w["total"] for w in recent)
        if not total:
            return None  # no data is not a healthy reading
        burn = ((total - sum(w["good"] for w in recent)) / total) / (1 - objective)
        evidence = {
            "incident_id": incident_id,
            "burn_rate": round(burn, 3),
            "threshold": PAGE_BURN,
            "windows": len(recent),
            "provenance": recent[-1].get("provenance", "unknown"),
        }
        if burn >= PAGE_BURN:
            self.fire("slo_page_burn", evidence)
        else:
            self.ok("slo_page_burn", evidence)
        return burn

    def on_plant_events(self, incident_id: str, events: Sequence[Mapping[str, Any]], applied_at: datetime) -> None:
        for e in events:
            if e.get("event") in ("self-heal", "reconcile") and datetime.fromisoformat(e["at"]) >= applied_at:
                self.fire(
                    "controller_reverted_action",
                    {
                        "incident_id": incident_id,
                        "controller": e.get("controller"),
                        "how": e.get("event"),
                        "reverted": e.get("reverted"),
                        "at": e["at"],
                        "provenance": "simulated",
                    },
                )

    def controller_aligned(self, incident_id: str, reason: str) -> int | None:
        """Desired state aligned with our fix (PR merged and synced) or the incident resolved: clear at once."""
        if not self.firing("controller_reverted_action"):
            return None
        self._streak("controller_reverted_action", reset=True)
        return self._transition("controller_reverted_action", False, {"incident_id": incident_id, "reason": reason})

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.store.transaction() as tx:
            return list(tx.alerts(limit))
