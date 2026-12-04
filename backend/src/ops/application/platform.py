"""Platform health read model for /platform/status (R13, R17): worker heartbeat, queue, alerts, own SLO, telemetry
export state, simulated-plant parameters and degraded labels. It stays readable when the store is down: the answer
then says so (read-only) instead of failing."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ops.domain.errors import DomainError
from ops.domain.ports import Clock, Plant, TransactionalStore

ACTIVE = ("EXECUTING", "VERIFYING")


class PlatformStatus:
    def __init__(
        self, store: TransactionalStore, clock: Clock, plant: Plant | None, telemetry: Any = None, llm: Any = None
    ) -> None:
        self.store, self.clock, self.plant, self.telemetry = store, clock, plant, telemetry
        self.llm = llm  # callable -> reasoning chain description (composition root); None = not configured

    def status(self, instance: str, telemetry: Any = None) -> dict[str, Any]:
        now = self.clock.now()
        telemetry = telemetry or self.telemetry
        out: dict[str, Any] = {"instance": instance, "at": now.isoformat(), "degraded": []}
        if telemetry is not None:
            out["telemetry"] = telemetry.status()
            out["own_slo"] = telemetry.own_slo()
            if out["telemetry"]["degraded"]:
                out["degraded"].append(out["telemetry"]["label"])
        chain = self.llm() if self.llm else []
        out["llm"] = {
            "chain": chain,
            "label": "LLM provider chain with rotating key pools; rules adapter as the labelled fallback"
            if chain
            else "no LLM configured: rules adapter only (labelled)",
        }
        if not chain:
            out["degraded"].append("no LLM configured: attribution uses the rules adapter (not an AI demonstration)")
        try:
            ready = self.store.ready()
            with self.store.transaction() as tx:
                beats = list(tx.heartbeats())
                queue = dict(tx.outbox_stats(now))
                alerts = list(tx.alerts(20))
                kill = tx.read_control("kill_switch")
        except DomainError as exc:
            out.update(store={"ready": False, "reason": exc.message}, read_only=True)
            out["degraded"].append("shared store unavailable: actions fail closed, UI is read-only")
            return out
        worker = next((b for b in beats if b["component"] == "worker"), None)
        age = (now - datetime.fromisoformat(worker["beat_at"])).total_seconds() if worker else None
        out.update(
            store=ready,
            read_only=not ready["ready"],
            queue=queue,
            alerts=alerts,
            worker={"heartbeat": worker, "age_s": age, "alive": age is not None and age <= 30},
            kill_switch=bool(((kill or {}).get("value") or {}).get("on")),
            kill_switch_detail=(kill or {}).get("value"),
        )
        if age is None or age > 30:
            out["degraded"].append("worker heartbeat missing or stale: queued actions are not being executed")
        plants = []
        if self.plant is not None:
            for row in self.store.incidents({"limit": 50}):
                snap = self.plant.snapshot(row["incident_id"]) if row["status"] in ACTIVE else None
                if snap:
                    plants.append(
                        {
                            k: snap[k]
                            for k in (
                                "incident_id",
                                "model",
                                "provenance",
                                "seed",
                                "now",
                                "live",
                                "desired",
                                "reverts",
                                "calibration",
                                "retries_enabled",
                                "flags",
                            )
                        }
                    )
        out["plants"] = plants
        return out
