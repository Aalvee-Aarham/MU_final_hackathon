"""In-memory TransactionalStore: a test double that implements the store port (AGENTS.md: core test doubles only via
ports). One global lock makes every transaction serializable, and any exception restores the snapshot taken at the
start, so commit/rollback behave like the PostgreSQL adapter's. It is never wired into the running app."""

from __future__ import annotations

import copy
import threading
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from ops.domain.errors import ConcurrencyConflict


class _Tx:
    def __init__(self, data: dict[str, Any], now: Any) -> None:
        self.d, self.now = data, now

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
            self.d["outbox"].append(
                {
                    **copy.deepcopy(dict(o)),
                    "status": "pending",
                    "id": len(self.d["outbox"]) + 1,
                    "attempts": 0,
                    "lease_owner": None,
                    "lease_until": None,
                    "available_at": self.now(),  # the SQL default is now()
                    "receipt": None,
                }
            )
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
        if rows:
            ts = [r[2] for r in rows]
            self.d["run_stats"][run["run_id"]] = {
                "total": len(rows),
                "errors": sum(1 for r in rows if r[5] != "success"),
                "max_attempt": max(r[6] for r in rows),
                "seconds": (max(ts) - min(ts)).total_seconds() + 1,
            }

    # ---- worker side ----------------------------------------------------------------------------------------------

    def claim_outbox(self, owner: str, now: datetime, lease_seconds: int) -> dict[str, Any] | None:
        # same order as Postgres: longest-waiting first, so a row that keeps rescheduling cannot starve newer rows
        for row in sorted(self.d["outbox"], key=lambda r: (r["available_at"], r["id"])):
            ready = row["status"] == "pending" and row["available_at"] <= now
            expired = row["status"] == "leased" and row["lease_until"] < now
            if ready or expired:
                row.update(
                    status="leased",
                    lease_owner=owner,
                    lease_until=now + timedelta(seconds=lease_seconds),
                    attempts=row["attempts"] + 1,
                )
                return copy.deepcopy(row)
        return None

    def _leased(self, row_id: int, owner: str) -> dict[str, Any] | None:
        row = next((r for r in self.d["outbox"] if r["id"] == row_id), None)
        return row if row and row["status"] == "leased" and row["lease_owner"] == owner else None

    def renew_lease(self, row_id: int, owner: str, until: datetime) -> bool:
        row = self._leased(row_id, owner)
        if row:
            row["lease_until"] = until
        return row is not None

    def finish_outbox(
        self,
        row_id: int,
        owner: str,
        status: str,
        receipt: Mapping[str, Any] | None,
        available_at: datetime | None = None,
    ) -> bool:
        if status not in ("done", "pending", "dead"):
            raise ValueError(f"unknown outbox status {status!r}")
        row = self._leased(row_id, owner)
        if row:
            row.update(status=status, receipt=copy.deepcopy(receipt), lease_owner=None, lease_until=None)
            if available_at is not None:
                row["available_at"] = available_at
        return row is not None

    def outbox_stats(self, now: datetime) -> dict[str, Any]:
        rows = self.d["outbox"]
        ready = [r for r in rows if r["status"] == "pending" and r["available_at"] <= now]
        oldest = min((r["available_at"] for r in ready), default=None)
        return {
            "pending": sum(r["status"] == "pending" for r in rows),
            "leased": sum(r["status"] == "leased" for r in rows),
            "dead": sum(r["status"] == "dead" for r in rows),
            "oldest_pending_age_s": (now - oldest).total_seconds() if oldest else None,
        }

    def beat(self, component: str, instance: str, at: datetime) -> None:
        self.d["heartbeats"][component] = {"component": component, "instance": instance, "beat_at": at.isoformat()}

    def heartbeats(self) -> list[dict[str, Any]]:
        return [copy.deepcopy(v) for _, v in sorted(self.d["heartbeats"].items())]

    def fire_alert(self, name: str, at: datetime, evidence: Mapping[str, Any]) -> int | None:
        if any(a["name"] == name and a["state"] == "firing" for a in self.d["alerts"]):
            return None
        row = {
            "id": len(self.d["alerts"]) + 1,
            "name": name,
            "state": "firing",
            "fired_at": at.isoformat(),
            "cleared_at": None,
            "evidence": copy.deepcopy(dict(evidence)),
        }
        self.d["alerts"].append(row)
        return row["id"]

    def clear_alert(self, name: str, at: datetime, evidence: Mapping[str, Any]) -> int | None:
        row = next((a for a in self.d["alerts"] if a["name"] == name and a["state"] == "firing"), None)
        if row is None:
            return None
        row.update(state="cleared", cleared_at=at.isoformat())
        row["evidence"]["cleared"] = copy.deepcopy(dict(evidence))
        return row["id"]

    def alerts(self, limit: int) -> list[dict[str, Any]]:
        return copy.deepcopy(sorted(self.d["alerts"], key=lambda a: -a["id"])[:limit])

    def notify(self, key: str, channel: str, payload: Mapping[str, Any], at: datetime) -> bool:
        if key in self.d["notifications"]:
            return False
        self.d["notifications"][key] = {
            "channel": channel,
            "payload": copy.deepcopy(dict(payload)),
            "created_at": at.isoformat(),
        }
        return True


class MemoryStore:
    def __init__(self, clock: Any = None) -> None:
        self.clock = clock  # stands in for the database's now(); defaults to the wall clock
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
            "run_stats": {},
            "heartbeats": {},
            "alerts": [],
            "notifications": {},
            "seq": 0,
        }
        self.is_ready = True

    @contextmanager
    def transaction(self) -> Iterator[_Tx]:
        with self._lock:
            snapshot = copy.deepcopy(self.data)
            try:
                yield _Tx(self.data, self._now)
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

    def corrections(self) -> list[dict[str, Any]]:
        """Active corrections, oldest first: the read the Postgres store offers (R14 reuse)."""
        with self._lock:
            rows = [copy.deepcopy(c) for c in self.data["corrections"] if c.get("active", True)]
        return sorted(rows, key=lambda c: str(c.get("created_at") or ""))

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

    def _now(self) -> datetime:
        return self.clock.now() if self.clock else datetime.now(UTC)

    def run_stats(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.data["run_stats"].get(run_id)
            return copy.deepcopy(row) if row else None

    def ready(self) -> dict[str, Any]:
        return {"ready": self.is_ready, "reason": "ok" if self.is_ready else "store down", "migrations": ["memory"]}
