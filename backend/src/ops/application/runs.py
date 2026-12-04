"""Run (replay) creation: POST /runs (plan.md §7.1). Stores the request rows for recompute without re-ingest (R1)
and writes a `run_pipeline` outbox row that the worker turns into stages. It never seeds an incident with a preset
cause (R6): incidents appear only when the Observe stage detects one from the data."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from ops.domain import capabilities as cap
from ops.domain.capabilities import Actor
from ops.domain.errors import DomainError
from ops.domain.ports import Clock, TransactionalStore


@dataclass(frozen=True, slots=True)
class LoadedDataset:
    reading: str  # corrected | legacy (Part I as written)
    sha256: str
    window_start: str
    rows: Sequence[Sequence[Any]]  # (timestamp_s, route, service, outcome, attempt, is_canary, mesh_rejected, latency)


DatasetLoader = Callable[[str], LoadedDataset]


class RunService:
    def __init__(self, store: TransactionalStore, clock: Clock, load: DatasetLoader) -> None:
        self.store, self.clock, self.load = store, clock, load

    def start(
        self,
        body: Mapping[str, Any],
        actor: Actor,
        *,
        trigger: Mapping[str, Any] | None = None,
        claim: str | None = None,
    ) -> dict[str, Any]:
        """`claim` (e.g. an alert's fingerprint and start) is appended as stream `claim` in the same transaction as
        the run, so a redelivery raises ConcurrencyConflict and starts nothing; `trigger` is stored on the run."""
        source, dataset = body.get("source"), body.get("dataset")
        if source not in ("fixture", "live"):
            raise DomainError("VALIDATION_ERROR", "source must be fixture or live")
        if not isinstance(dataset, str) or not dataset:
            raise DomainError("VALIDATION_ERROR", "field 'dataset' is required")
        if source == "live":
            raise DomainError(
                "DEGRADED_DEPENDENCY",
                "live replay is not wired yet",
                "Stream 2 owns the live Collector path; use source=fixture meanwhile.",
            )
        cap.require(actor, "start_run")
        ds = self.load(dataset)  # raises NOT_FOUND for an unknown dataset; never substitutes another
        reading = body.get("reading") or ds.reading
        if reading != ds.reading:
            raise DomainError("VALIDATION_ERROR", f"dataset {dataset} is the {ds.reading} reading, not {reading}")
        run_id = f"R-{uuid.uuid4().hex[:8]}"
        start = datetime.fromisoformat(ds.window_start)
        rows = [
            (run_id, i + 1, start + timedelta(seconds=r[0]), r[1], r[2], r[3], r[4], r[5], r[6], r[7])
            for i, r in enumerate(ds.rows)
        ]
        now = self.clock.now().isoformat()
        run = {
            "run_id": run_id,
            "source": source,
            "reading": reading,
            "seed": body.get("seed"),
            "fixture_sha256": ds.sha256,
            "time_offsets": {},
            "started_at": now,
            "status": "started",
        }
        event = {
            "event_id": str(uuid.uuid4()),
            "type": "run_started",
            "actor": actor.id,
            "role": actor.role,
            "occurred_at": now,
            "payload": {
                "dataset": dataset,
                **run,
                "request_rows": len(rows),
                **({"trigger": dict(trigger)} if trigger else {}),
            },
        }
        with self.store.transaction() as tx:
            if claim:
                received = {**event, "event_id": str(uuid.uuid4()), "type": "alert_received"}
                tx.append(claim, 0, [{**received, "payload": {"run_id": run_id, **dict(trigger or {})}}])
            tx.store_run(run, rows)
            tx.append(
                f"run:{run_id}",
                0,
                [event],
                [
                    {
                        "event_id": event["event_id"],
                        "kind": "run_pipeline",
                        "payload": {"run_id": run_id, "dataset": dataset, "reading": reading},
                    }
                ],
            )
        return {
            "run_id": run_id,
            "status": "started",
            "reading": reading,
            "request_rows": len(rows),
            "fixture_sha256": ds.sha256,
        }
