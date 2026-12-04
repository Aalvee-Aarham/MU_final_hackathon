"""The ten ports required by statement §19 (plan.md §5.2). Domain owns them; adapters implement them.

Signatures are the shared contract between the three streams. Change one only after telling the other
owners (AGENTS.md). Payloads are plain mappings at first; tighten them into dataclasses as each stream lands.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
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
    def append(self, stream_id: str, expected_version: int, events: Sequence[Record],
               outbox: Sequence[Record] = ()) -> int: ...  # one transaction (D13)
    def load(self, stream_id: str) -> Sequence[Record]: ...


class Clock(Protocol):
    def now(self) -> datetime: ...  # replay clock for decisions (D6), wall clock only for recorded_at


class IncidentCommand(Protocol):  # driving port: API and UI call this, never the DB
    def dispatch(self, command: Record, actor: Record) -> Record: ...
    def query(self, view: str, params: Record) -> Record: ...
