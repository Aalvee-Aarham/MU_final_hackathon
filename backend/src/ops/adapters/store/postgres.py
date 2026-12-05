"""PostgreSQL AuditStore / TransactionalStore (D3, D13, D14). Raw SQL through psycopg 3; no ORM.

Guarantees, all enforced by the database rather than by either API process:
- events, outbox rows, idempotency settlement and the projection commit in one transaction;
- UNIQUE(stream_id, version) turns a concurrent append into ConcurrencyConflict (optimistic concurrency);
- PRIMARY KEY(scope, key) serialises two requests carrying the same idempotency key across api-1 and api-2.
"""

from __future__ import annotations

import atexit
import os
from collections.abc import Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool, PoolTimeout

from ops.domain.errors import ConcurrencyConflict, DomainError

MIGRATIONS_DIR = Path(__file__).resolve().parents[4] / "migrations"
EVENT_COLUMNS = (
    "global_seq, stream_id, version, event_id::text AS event_id, type, actor, actor_role AS role, "
    "occurred_at, recorded_at, payload, schema_version, causation_id::text AS causation_id, "
    "correlation_id::text AS correlation_id"
)


def _event_row(r: Mapping[str, Any]) -> dict[str, Any]:
    d = dict(r)
    d["occurred_at"] = r["occurred_at"].isoformat()
    d["recorded_at"] = r["recorded_at"].isoformat()
    return d


class PgTransaction:
    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn

    def load(self, stream_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            f"SELECT {EVENT_COLUMNS} FROM events WHERE stream_id = %s ORDER BY version", (stream_id,)
        ).fetchall()
        return [_event_row(r) for r in rows]

    def version(self, stream_id: str) -> int:
        return self.conn.execute(
            "SELECT coalesce(max(version), 0) AS v FROM events WHERE stream_id = %s", (stream_id,)
        ).fetchone()["v"]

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
        version = expected_version
        try:
            for e in events:
                version += 1
                self.conn.execute(
                    "INSERT INTO events (stream_id, version, event_id, type, actor, actor_role, occurred_at, payload,"
                    " causation_id, correlation_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        stream_id,
                        version,
                        e["event_id"],
                        e["type"],
                        e["actor"],
                        e.get("role"),
                        datetime.fromisoformat(e["occurred_at"]),
                        Jsonb(e["payload"]),
                        e.get("causation_id"),
                        e.get("correlation_id"),
                    ),
                )
            for o in outbox:
                self.conn.execute(
                    "INSERT INTO outbox (event_id, kind, payload) VALUES (%s, %s, %s)",
                    (o["event_id"], o["kind"], Jsonb(o["payload"])),
                )
        except psycopg.errors.UniqueViolation as exc:
            # The transaction is now aborted, so it cannot be queried again; the caller retries in a new one.
            raise ConcurrencyConflict(stream_id, expected_version, -1) from exc
        return version

    def claim_key(self, scope: str, key: str, digest: str) -> dict[str, Any] | None:
        inserted = self.conn.execute(
            "INSERT INTO idempotency (scope, key, digest, status) VALUES (%s, %s, %s, 'pending') "
            "ON CONFLICT (scope, key) DO NOTHING RETURNING key",
            (scope, key, digest),
        ).fetchone()
        if inserted is not None:
            return None
        return self.conn.execute(
            "SELECT digest, status, result FROM idempotency WHERE scope = %s AND key = %s", (scope, key)
        ).fetchone()

    def settle_key(self, scope: str, key: str, status: str, result: Mapping[str, Any]) -> None:
        self.conn.execute(
            "UPDATE idempotency SET status = %s, result = %s WHERE scope = %s AND key = %s",
            (status, Jsonb(dict(result)), scope, key),
        )

    def read_control(self, key: str) -> dict[str, Any] | None:
        return self.conn.execute("SELECT value, version FROM control WHERE key = %s", (key,)).fetchone()

    def write_control(self, key: str, value: Any, expected_version: int) -> int:
        if expected_version == 0:
            row = self.conn.execute(
                "INSERT INTO control (key, value, version) VALUES (%s, %s, 1) "
                "ON CONFLICT (key) DO NOTHING RETURNING version",
                (key, Jsonb(value)),
            ).fetchone()
        else:
            row = self.conn.execute(
                "UPDATE control SET value = %s, version = version + 1 WHERE key = %s AND "
                "version = %s RETURNING version",
                (Jsonb(value), key, expected_version),
            ).fetchone()
        if row is None:
            raise ConcurrencyConflict(f"control:{key}", expected_version, -1)
        return row["version"]

    def save_projection(
        self, incident_id: str, status: str, severity: str | None, doc: Mapping[str, Any], last_seq: int
    ) -> None:
        self.conn.execute(
            "INSERT INTO incident_view (incident_id, status, severity, doc, last_seq) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (incident_id) DO UPDATE SET status = EXCLUDED.status, severity = EXCLUDED.severity, "
            "doc = EXCLUDED.doc, last_seq = EXCLUDED.last_seq",
            (incident_id, status, severity, Jsonb(doc), last_seq),
        )

    def save_correction(self, c: Mapping[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO corrections (id, key, incident_id, before, after, rationale, actor, created_at, version, "
            "active) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                c["id"],
                Jsonb(c["key"]),
                c["incident_id"],
                Jsonb(c["before"]),
                Jsonb(c["after"]),
                c["rationale"],
                c["actor"],
                datetime.fromisoformat(c["created_at"]),
                c["version"],
                c["active"],
            ),
        )

    def take_quota(self, hour_bucket: datetime, limit: int) -> bool:
        if limit <= 0:
            return False
        row = self.conn.execute(
            "INSERT INTO action_quota (hour_bucket, executed) VALUES (%s, 1) ON CONFLICT (hour_bucket) DO UPDATE "
            "SET executed = action_quota.executed + 1 WHERE action_quota.executed < %s RETURNING executed",
            (hour_bucket, limit),
        ).fetchone()
        return row is not None

    def store_run(self, run: Mapping[str, Any], rows: Sequence[Sequence[Any]]) -> None:
        self.conn.execute(
            "INSERT INTO runs (run_id, source, reading, seed, fixture_sha256, time_offsets, started_at, status) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (
                run["run_id"],
                run["source"],
                run["reading"],
                run.get("seed"),
                run["fixture_sha256"],
                Jsonb(run.get("time_offsets") or {}),
                datetime.fromisoformat(run["started_at"]),
                run["status"],
            ),
        )
        with self.conn.cursor().copy(
            "COPY request_rows (run_id, row_no, ts, route, service, outcome, attempt, is_canary, mesh_rejected, "
            "latency_ms) FROM STDIN"
        ) as copy:
            for r in rows:
                copy.write_row(r)

    # ---- worker side (stream 3B) ----------------------------------------------------------------------------------

    def claim_outbox(self, owner: str, now: datetime, lease_seconds: int) -> dict[str, Any] | None:
        row = self.conn.execute(
            "UPDATE outbox SET status = 'leased', lease_owner = %s, lease_until = %s + make_interval(secs => %s), "
            "attempts = attempts + 1 WHERE id = (SELECT id FROM outbox WHERE (status = 'pending' AND available_at "
            "<= %s) OR (status = 'leased' AND lease_until < %s) ORDER BY available_at, id FOR UPDATE SKIP LOCKED LIMIT 1) "
            "RETURNING id, event_id::text AS event_id, kind, payload, attempts, lease_owner, lease_until",
            (owner, now, lease_seconds, now, now),
        ).fetchone()
        return dict(row) if row else None

    def renew_lease(self, row_id: int, owner: str, until: datetime) -> bool:
        row = self.conn.execute(
            "UPDATE outbox SET lease_until = %s WHERE id = %s AND status = 'leased' AND lease_owner = %s RETURNING id",
            (until, row_id, owner),
        ).fetchone()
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
        row = self.conn.execute(
            "UPDATE outbox SET status = %s, receipt = %s, lease_owner = NULL, lease_until = NULL, "
            "available_at = coalesce(%s, available_at) WHERE id = %s AND status = 'leased' AND lease_owner = %s "
            "RETURNING id",
            (status, Jsonb(receipt) if receipt is not None else None, available_at, row_id, owner),
        ).fetchone()
        return row is not None

    def outbox_stats(self, now: datetime) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT count(*) FILTER (WHERE status = 'pending') AS pending, "
            "count(*) FILTER (WHERE status = 'leased') AS leased, count(*) FILTER (WHERE status = 'dead') AS dead, "
            "extract(epoch FROM %s - min(available_at) FILTER (WHERE status = 'pending' AND available_at <= %s)) "
            "AS oldest_pending_age_s FROM outbox",
            (now, now),
        ).fetchone()
        age = row["oldest_pending_age_s"]
        return {**dict(row), "oldest_pending_age_s": float(age) if age is not None else None}

    def beat(self, component: str, instance: str, at: datetime) -> None:
        self.conn.execute(
            "INSERT INTO heartbeats (component, instance, beat_at) VALUES (%s, %s, %s) ON CONFLICT (component) "
            "DO UPDATE SET instance = EXCLUDED.instance, beat_at = EXCLUDED.beat_at",
            (component, instance, at),
        )

    def heartbeats(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT component, instance, beat_at FROM heartbeats ORDER BY component").fetchall()
        return [{**r, "beat_at": r["beat_at"].isoformat() if r["beat_at"] else None} for r in rows]

    def fire_alert(self, name: str, at: datetime, evidence: Mapping[str, Any]) -> int | None:
        row = self.conn.execute(
            "INSERT INTO alerts (name, state, fired_at, evidence) VALUES (%s, 'firing', %s, %s) "
            "ON CONFLICT (name) WHERE state = 'firing' DO NOTHING RETURNING id",
            (name, at, Jsonb(evidence)),
        ).fetchone()
        return row["id"] if row else None

    def clear_alert(self, name: str, at: datetime, evidence: Mapping[str, Any]) -> int | None:
        row = self.conn.execute(
            "UPDATE alerts SET state = 'cleared', cleared_at = %s, evidence = evidence || %s "
            "WHERE name = %s AND state = 'firing' RETURNING id",
            (at, Jsonb({"cleared": evidence}), name),
        ).fetchone()
        return row["id"] if row else None

    def alerts(self, limit: int) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id, name, state, fired_at, cleared_at, evidence FROM alerts ORDER BY id DESC LIMIT %s", (limit,)
        ).fetchall()
        return [
            {
                **r,
                "fired_at": r["fired_at"].isoformat() if r["fired_at"] else None,
                "cleared_at": r["cleared_at"].isoformat() if r["cleared_at"] else None,
            }
            for r in rows
        ]

    def notify(self, key: str, channel: str, payload: Mapping[str, Any], at: datetime) -> bool:
        row = self.conn.execute(
            "INSERT INTO notifications (key, channel, payload, created_at) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (key) DO NOTHING RETURNING key",
            (key, channel, Jsonb(payload), at),
        ).fetchone()
        return row is not None


class PostgresStore:
    """One connection pool per process (a new connection per request cost ~40 ms and capped an API near 60 req/s).
    Every checkout is health-checked, so connections broken by a database restart are replaced, not reused. The pool
    holds connections only: no state, kill switch or approval is cached here (AGENTS.md)."""

    def __init__(self, url: str, connect_timeout: int = 2, pool_max: int | None = None) -> None:
        self.url, self.connect_timeout = url, connect_timeout
        self.pool = ConnectionPool(
            url,
            min_size=1,
            max_size=pool_max or int(os.environ.get("PG_POOL_MAX", "10")),
            kwargs={"row_factory": dict_row, "connect_timeout": connect_timeout, "options": "-c timezone=UTC"},
            check=ConnectionPool.check_connection,
            timeout=connect_timeout,
            open=False,
            name="ops-store",
        )
        self.pool.open(wait=False)  # a database that is down at start-up is retried in the background
        atexit.register(self.pool.close)

    @contextmanager
    def _connect(self) -> Iterator[psycopg.Connection]:
        with ExitStack() as stack:
            try:
                conn = stack.enter_context(self.pool.connection())
            except (PoolTimeout, psycopg.OperationalError, OSError) as exc:
                # Fail closed (R5): without the shared store no decision is recorded, so none is taken.
                raise DomainError(
                    "DEGRADED_DEPENDENCY", "the shared store is unavailable; actions fail closed", type(exc).__name__
                ) from exc
            yield conn  # body errors pass through; the pool rolls the transaction back and keeps or drops the conn

    @contextmanager
    def transaction(self) -> Iterator[PgTransaction]:
        with self._connect() as conn, conn.transaction():
            yield PgTransaction(conn)

    def _query(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return conn.execute(sql, params).fetchall()

    def incidents(self, filters: Mapping[str, Any]) -> list[dict[str, Any]]:
        where, params = [], []
        for col in ("status", "severity"):
            if filters.get(col):
                where.append(f"{col} = %s")
                params.append(filters[col])
        if filters.get("service"):
            where.append("doc->>'service' = %s")
            params.append(filters["service"])
        sql = "SELECT incident_id, status, severity, doc, last_seq FROM incident_view"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY last_seq DESC, incident_id LIMIT %s OFFSET %s"  # inbox: most recently changed first
        params += [int(filters.get("limit", 100)), int(filters.get("offset", 0))]
        return self._query(sql, params)

    def incident(self, incident_id: str) -> dict[str, Any] | None:
        rows = self._query(
            "SELECT incident_id, status, severity, doc, last_seq FROM incident_view WHERE incident_id = %s",
            (incident_id,),
        )
        return rows[0] if rows else None

    def events(self, stream_id: str) -> list[dict[str, Any]]:
        return [
            _event_row(r)
            for r in self._query(
                f"SELECT {EVENT_COLUMNS} FROM events WHERE stream_id = %s ORDER BY version", (stream_id,)
            )
        ]

    def all_events(self) -> list[dict[str, Any]]:
        return [_event_row(r) for r in self._query(f"SELECT {EVENT_COLUMNS} FROM events ORDER BY global_seq")]

    def projection_rows(self) -> list[dict[str, Any]]:
        return self._query(
            "SELECT incident_id, status, severity, doc, last_seq FROM incident_view ORDER BY incident_id"
        )

    def corrections(self) -> list[dict[str, Any]]:
        rows = self._query(
            "SELECT id, key, incident_id, before, after, rationale, actor, created_at, version FROM corrections "
            "WHERE active ORDER BY created_at"
        )
        for r in rows:
            r["created_at"] = r["created_at"].isoformat() if r["created_at"] else None
        return rows

    def runs(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._query(
            "SELECT r.run_id, r.source, r.reading, r.seed, r.started_at, r.status, "
            "(SELECT e.payload->>'dataset' FROM events e WHERE e.stream_id = 'run:' || r.run_id AND e.version = 1) "
            "AS dataset FROM runs r ORDER BY r.started_at DESC LIMIT %s",
            (limit,),
        )
        for r in rows:
            r["started_at"] = r["started_at"].isoformat() if r["started_at"] else None
        return rows

    def run(self, run_id: str) -> dict[str, Any] | None:
        rows = self._query(
            "SELECT r.run_id, r.source, r.reading, r.seed, r.fixture_sha256, r.time_offsets, "
            "r.started_at, r.status, (SELECT count(*) FROM request_rows q WHERE q.run_id = r.run_id) "
            "AS request_rows FROM runs r WHERE r.run_id = %s",
            (run_id,),
        )
        if not rows:
            return None
        row = rows[0]
        row["started_at"] = row["started_at"].isoformat() if row["started_at"] else None
        return row

    def run_stats(self, run_id: str) -> dict[str, Any] | None:
        rows = self._query(
            "SELECT count(*) AS total, count(*) FILTER (WHERE outcome <> 'success') AS errors, "
            "max(attempt) AS max_attempt, extract(epoch FROM max(ts) - min(ts)) + 1 AS seconds "
            "FROM request_rows WHERE run_id = %s",
            (run_id,),
        )
        row = rows[0] if rows else None
        if not row or not row["total"]:
            return None
        return {
            "total": row["total"],
            "errors": row["errors"],
            "max_attempt": row["max_attempt"],
            "seconds": float(row["seconds"]),
        }

    def ready(self) -> dict[str, Any]:
        try:
            rows = self._query("SELECT version FROM schema_migrations ORDER BY version")
        except DomainError as exc:
            return {"ready": False, "reason": exc.detail or exc.code, "migrations": []}
        except psycopg.errors.UndefinedTable:
            return {"ready": False, "reason": "migrations not applied", "migrations": []}
        applied = [r["version"] for r in rows]
        expected = [p.stem for p in sorted(MIGRATIONS_DIR.glob("*.sql"))]
        missing = [m for m in expected if m not in applied]
        return {
            "ready": not missing,
            "reason": f"missing migrations {missing}" if missing else "ok",
            "migrations": applied,
        }

    def migrate(self) -> list[str]:
        """Apply migrations in file order, each once, recording them in schema_migrations."""
        applied_now = []
        with self._connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, "
                "applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
            )
            conn.commit()
            for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
                with conn.transaction():
                    done = conn.execute("SELECT 1 FROM schema_migrations WHERE version = %s", (path.stem,)).fetchone()
                    if done:
                        continue
                    conn.execute(path.read_text(encoding="utf-8"))
                    conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.stem,))
                    applied_now.append(path.stem)
        return applied_now
