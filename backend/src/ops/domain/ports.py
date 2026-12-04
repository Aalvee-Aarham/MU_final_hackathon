"""The ten ports required by statement §19 (plan.md §5.2). Domain owns them; adapters implement them.

Signatures are the shared contract between the three streams. Change one only after telling the other
owners (AGENTS.md). Payloads are plain mappings at first; tighten them into dataclasses as each stream lands.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Any, Protocol

Record = Mapping[str, Any]  # canonical record: normalized fields + "raw" + "provenance" + scoped "id" (D22)


class MetricsQuery(Protocol):
    def instant(self, selector: str, at: datetime) -> Sequence[Record]: ...
    def range(self, selector: str, start: datetime, end: datetime, step_s: int) -> Sequence[Record]: ...


class LogQuery(Protocol):
    def search(self, selector: str, start: datetime, end: datetime, limit: int) -> Sequence[Record]: ...


class TraceQuery(Protocol):
    def get(self, trace_id: str) -> Sequence[Record]: ...
    def search(self, query: str, start: datetime, end: datetime, limit: int) -> Sequence[Record]: ...


class ChangeEvent(Protocol):
    def list(self, start: datetime, end: datetime, sources: Sequence[str]) -> Sequence[Record]: ...
    def sources_searched(self) -> Mapping[str, str]: ...  # source -> found | empty | unavailable(<reason>)


class Remediation(Protocol):
    def dry_run(self, command: Record) -> Record: ...
    def apply(self, command: Record, idempotency_key: str) -> Record: ...  # returns a receipt
    def inspect(self, idempotency_key: str) -> Record | None: ...
    def compensate(self, receipt: Record) -> Record: ...


class Reasoning(Protocol):
    def step(self, context: Record) -> str: ...  # raw model text; the application validates it (plan.md §10.3)


class Notification(Protocol):
    def publish(self, event: Record, idempotency_key: str) -> None: ...


class AuditStore(Protocol):
    def append(
        self, stream_id: str, expected_version: int, events: Sequence[Record], outbox: Sequence[Record] = ()
    ) -> int: ...  # one transaction (D13)
    def load(self, stream_id: str) -> Sequence[Record]: ...


class Transaction(Protocol):
    """One database transaction (D13): events, outbox, idempotency, projection and control commit together or not
    at all. A refusal is recorded in its own transaction so that the refused command never consumes its key."""

    def load(self, stream_id: str) -> Sequence[Record]: ...
    def version(self, stream_id: str) -> int: ...
    def append(
        self, stream_id: str, expected_version: int, events: Sequence[Record], outbox: Sequence[Record] = ()
    ) -> int: ...  # raises ConcurrencyConflict; returns the new version
    def claim_key(self, scope: str, key: str, digest: str) -> Record | None: ...  # None = newly claimed
    def settle_key(self, scope: str, key: str, status: str, result: Record) -> None: ...
    def read_control(self, key: str) -> Record | None: ...  # {"value": ..., "version": int}
    def write_control(self, key: str, value: Any, expected_version: int) -> int: ...
    def save_projection(
        self, incident_id: str, status: str, severity: str | None, doc: Record, last_seq: int
    ) -> None: ...
    def save_correction(self, correction: Record) -> None: ...
    def take_quota(self, hour_bucket: datetime, limit: int) -> bool: ...  # False = the hourly action quota is spent

    def store_run(self, run: Record, rows: Sequence[Sequence[Any]]) -> None: ...  # runs row + request_rows (COPY)


class TransactionalStore(Protocol):
    def transaction(self) -> AbstractContextManager[Transaction]: ...  # commit on exit, roll back on exception
    def incidents(self, filters: Record) -> Sequence[Record]: ...
    def incident(self, incident_id: str) -> Record | None: ...
    def events(self, stream_id: str) -> Sequence[Record]: ...
    def all_events(self) -> Sequence[Record]: ...  # ordered by global_seq, for projection rebuilds
    def projection_rows(self) -> Sequence[Record]: ...
    def run(self, run_id: str) -> Record | None: ...
    def ready(self) -> Record: ...  # {"ready": bool, "reason": str, "migrations": [...]}


class Clock(Protocol):
    def now(self) -> datetime: ...  # replay clock for decisions (D6), wall clock only for recorded_at


class IncidentCommand(Protocol):  # driving port: API and UI call this, never the DB
    def dispatch(self, command: Record, actor: Record) -> Record: ...
    def query(self, view: str, params: Record) -> Record: ...
