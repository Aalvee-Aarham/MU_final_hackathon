"""Pipeline stage runner shell (stream 3B §3). It owns ordering, stage events and failure isolation; the stage bodies
(observe/impact from Stream 1, attribution/agent from Stream 2) are registered by the composition root. With no
bodies registered it records an honest `stage_stopped` instead of pretending the pipeline ran."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ops.domain.ports import Clock, TransactionalStore

log = logging.getLogger("ops.stages")
Stage = tuple[str, Callable[[Mapping[str, Any]], Mapping[str, Any]]]


class StageRunner:
    def __init__(self, store: TransactionalStore, clock: Clock, stages: Sequence[Stage] = ()) -> None:
        self.store, self.clock, self.stages = store, clock, list(stages)

    def _emit(self, run_id: str, kind: str, payload: Mapping[str, Any]) -> None:
        stream = f"run:{run_id}"
        event = {
            "event_id": str(uuid.uuid4()),
            "type": kind,
            "actor": "worker",
            "role": "system",
            "occurred_at": self.clock.now().isoformat(),
            "payload": dict(payload),
        }
        with self.store.transaction() as tx:
            tx.append(stream, tx.version(stream), [event])

    def run(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        run_id = payload["run_id"]
        if not self.stages:
            self._emit(
                run_id,
                "stage_stopped",
                {
                    "stage": None,
                    "reason": "no stage bodies registered in this "
                    "worker (observe/impact: Stream 1, attribution/agent: Stream 2)",
                },
            )
            return {"run_id": run_id, "stages": [], "status": "stopped"}
        context: dict[str, Any] = dict(payload)
        done = []
        for name, body in self.stages:
            self._emit(run_id, "stage_started", {"stage": name})
            try:
                context.update(body(context))
            except Exception as exc:  # isolate a failing stage: record it and stop, never continue on bad input
                log.exception("stage %s failed", name)
                self._emit(run_id, "stage_stopped", {"stage": name, "reason": f"{type(exc).__name__}: {exc}"[:300]})
                return {"run_id": run_id, "stages": done, "status": "stopped", "failed": name}
            self._emit(run_id, "stage_completed", {"stage": name})
            done.append(name)
        return {"run_id": run_id, "stages": done, "status": "completed"}
