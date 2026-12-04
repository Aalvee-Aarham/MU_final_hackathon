"""In-memory TransactionalStore: a test double that implements the store port (AGENTS.md: core test doubles only via
ports). One global lock makes every transaction serializable, and any exception restores the snapshot taken at the
start, so commit/rollback behave like the PostgreSQL adapter's. It is never wired into the running app."""

from __future__ import annotations

import copy
import threading
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from ops.domain.errors import ConcurrencyConflict


class _Tx:
    def __init__(self, data: dict[str, Any]) -> None:
        self.d = data

    def load(self, stream_id: str) -> list[dict[str, Any]]:
        return [copy.deepcopy(e) for e in self.d["events"] if e["stream_id"] == stream_id]

    def version(self, stream_id: str) -> int:
        return max((e["version"] for e in self.d["events"] if e["stream_id"] == stream_id), default=0)

    def append(
        self,
        stream_id: str,
        expected_version: int,
        events: Sequence[Mapping[str, Any]],
        outbox: Sequence[Mapping[str, Any]] = (),
    ) -> int:
        actual = self.version(stream_id)
        if actual != expected_version:
            raise ConcurrencyConflict(stream_id, expected_version, actual)
        ids = {e["event_id"] for e in self.d["events"]}
        v = expected_version
        for e in events:
            if e["event_id"] in ids:
                raise ConcurrencyConflict(stream_id, expected_version, actual)
            v += 1
            self.d["seq"] += 1
            self.d["events"].append(
                {
                    **copy.deepcopy(dict(e)),
                    "stream_id": stream_id,
                    "version": v,
                    "global_seq": self.d["seq"],
                    "recorded_at": datetime.now().isoformat(),
                }
            )
        known = {e["event_id"] for e in self.d["events"]}
        for o in outbox:
            if o["event_id"] not in known:
                raise ValueError("outbox row references an unknown event")  # FK, like the real schema
            self.d["outbox"].append({**copy.deepcopy(dict(o)), "status": "pending", "id": len(self.d["outbox"]) + 1})
        return v

    def claim_key(self, scope: str, key: str, digest: str) -> dict[str, Any] | None:
        row = self.d["idem"].get((scope, key))
        if row is not None:
            return copy.deepcopy(row)
        self.d["idem"][(scope, key)] = {"digest": digest, "status": "pending", "result": None}
        return None

    def settle_key(self, scope: str, key: str, status: str, result: Mapping[str, Any]) -> None:
        self.d["idem"][(scope, key)].update(status=status, result=copy.deepcopy(dict(result)))

    def read_control(self, key: str) -> dict[str, Any] | None:
        row = self.d["control"].get(key)
        return copy.deepcopy(row) if row else None

    def write_control(self, key: str, value: Any, expected_version: int) -> int:
        row = self.d["control"].get(key)
        if (row["version"] if row else 0) != expected_version:
            raise ConcurrencyConflict(f"control:{key}", expected_version, row["version"] if row else 0)
        self.d["control"][key] = {"value": copy.deepcopy(value), "version": expected_version + 1}
        return expected_version + 1

    def save_projection(
        self, incident_id: str, status: str, severity: str | None, doc: Mapping[str, Any], last_seq: int
    ) -> None:
        self.d["views"][incident_id] = {
            "incident_id": incident_id,
            "status": status,
            "severity": severity,
            "doc": copy.deepcopy(dict(doc)),
            "last_seq": last_seq,
        }

    def save_correction(self, c: Mapping[str, Any]) -> None:
        self.d["corrections"].append(copy.deepcopy(dict(c)))

    def take_quota(self, hour_bucket: datetime, limit: int) -> bool:
        used = self.d["quota"].get(hour_bucket, 0)
        if used >= limit:
            return False
        self.d["quota"][hour_bucket] = used + 1
        return True

    def store_run(self, run: Mapping[str, Any], rows: Sequence[Sequence[Any]]) -> None:
        if run["run_id"] in self.d["runs"]:
            raise ConcurrencyConflict(f"run:{run['run_id']}", 0, 1)
        self.d["runs"][run["run_id"]] = {**copy.deepcopy(dict(run)), "request_rows": len(rows)}


class MemoryStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.data: dict[str, Any] = {
            "events": [],
            "outbox": [],
            "idem": {},
            "control": {},
            "views": {},
            "corrections": [],
            "quota": {},
            "runs": {},
            "seq": 0,
        }
        self.is_ready = True

    @contextmanager
    def transaction(self) -> Iterator[_Tx]:
        with self._lock:
            snapshot = copy.deepcopy(self.data)
            try:
                yield _Tx(self.data)
            except BaseException:
                self.data.clear()
                self.data.update(snapshot)
                raise

    def incidents(self, filters: Mapping[str, Any]) -> list[dict[str, Any]]:
        with self._lock:
            rows = [copy.deepcopy(v) for _, v in sorted(self.data["views"].items())]
        for col in ("status", "severity"):
            if filters.get(col):
                rows = [r for r in rows if r[col] == filters[col]]
        if filters.get("service"):
            rows = [r for r in rows if r["doc"].get("service") == filters["service"]]
        off, lim = int(filters.get("offset", 0)), int(filters.get("limit", 100))
        return rows[off : off + lim]

    def incident(self, incident_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.data["views"].get(incident_id)
            return copy.deepcopy(row) if row else None

    def events(self, stream_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [copy.deepcopy(e) for e in self.data["events"] if e["stream_id"] == stream_id]

    def all_events(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(sorted(self.data["events"], key=lambda e: e["global_seq"]))

    def projection_rows(self) -> list[dict[str, Any]]:
        with self._lock:
            return [copy.deepcopy(v) for _, v in sorted(self.data["views"].items())]

    def run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.data["runs"].get(run_id)
            return copy.deepcopy(row) if row else None

    def ready(self) -> dict[str, Any]:
        return {"ready": self.is_ready, "reason": "ok" if self.is_ready else "store down", "migrations": ["memory"]}
