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
    def inspect(self, incident_id: str, idempotency_key: str) -> Record | None: ...  # keys are per incident
    def compensate(self, receipt: Record) -> Record: ...


class Plant(Protocol):
    """Post-action data source (stream 3B, D16). The simulated plant implements it; a live adapter would read the
    Collector-backed stores instead. Everything it returns carries its provenance."""

    def advance(self, incident_id: str, minutes: int) -> Record: ...  # {windows, live, desired, synced, events}
    def snapshot(self, incident_id: str) -> Record | None: ...  # current state, or None if never prepared
    def set_desired(self, incident_id: str, desired: Record, revision: str) -> None: ...  # a merged Git change


class GitOps(Protocol):
    """Desired-state repository for the Git-native remediation saga (R11, D15). Every call is idempotent."""

    def patch(self, target: Record, changes: Sequence[Record]) -> Record: ...  # field-level dry-run patch
    def push_branch(self, branch: str, target: Record, content: str, message: str) -> Record: ...
    def branch_sha(self, branch: str) -> str | None: ...
    def ci(self, branch: str, target: Record, intended: Sequence[str]) -> Record: ...
    def merge(self, branch: str, message: str) -> Record: ...  # never force; returns the merge SHA
    def delete_branch(self, branch: str) -> bool: ...
    def head_values(self, target: Record, fields: Sequence[str]) -> Record: ...
    def seed(self, history: Sequence[Record]) -> None: ...  # build the repository from stored history, once


class ControllerStatus(Protocol):
    """A GitOps controller's view of the desired-state repo (Argo CD): {"sync", "revision", "health"}. Read-only."""

    def status(self) -> Record: ...


class Telemetry(Protocol):
    """Self-observability (R13): spans and metrics for every stage, tool, action and saga step."""

    def span(self, name: str, attributes: Record) -> AbstractContextManager[Any]: ...
    def count(self, name: str, value: int, attributes: Record) -> None: ...


class Reasoning(Protocol):
    def step(self, context: Record) -> str: ...  # raw model text; the application validates it (plan.md §10.3)


class ExternalReadTools(Protocol):
    """Read tools on outside servers (MCP). `discover` returns name -> {"params": {arg: type}, "required": [...]}
    for tools the adapter will run; `call` returns raw text, which the core treats as untrusted data."""

    def discover(self) -> Mapping[str, Record]: ...
    def call(self, name: str, args: Mapping[str, Any]) -> str: ...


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

    # ---- worker side (stream 3B) ----------------------------------------------------------------------------------
    def claim_outbox(self, owner: str, now: datetime, lease_seconds: int) -> Record | None: ...
    # Oldest row that is pending and available, or leased with an expired lease (a dead worker's row). The claim
    # commits on its own so that the external effect runs outside any database transaction.
    def renew_lease(self, row_id: int, owner: str, until: datetime) -> bool: ...  # False = the lease was lost
    def finish_outbox(
        self, row_id: int, owner: str, status: str, receipt: Record | None, available_at: datetime | None = None
    ) -> bool: ...  # status done | pending (reschedule at available_at) | dead; False = the lease was lost
    def outbox_stats(self, now: datetime) -> Record: ...  # pending, leased, dead, oldest_pending_age_s (None = empty)
    def beat(self, component: str, instance: str, at: datetime) -> None: ...
    def heartbeats(self) -> Sequence[Record]: ...  # [{component, instance, beat_at}]
    def fire_alert(self, name: str, at: datetime, evidence: Record) -> int | None: ...  # None = already firing
    def clear_alert(self, name: str, at: datetime, evidence: Record) -> int | None: ...  # None = was not firing
    def alerts(self, limit: int) -> Sequence[Record]: ...  # newest first
    def notify(self, key: str, channel: str, payload: Record, at: datetime) -> bool: ...  # False = duplicate key


class TransactionalStore(Protocol):
    def transaction(self) -> AbstractContextManager[Transaction]: ...  # commit on exit, roll back on exception
    def incidents(self, filters: Record) -> Sequence[Record]: ...
    def incident(self, incident_id: str) -> Record | None: ...
    def events(self, stream_id: str) -> Sequence[Record]: ...
    def all_events(self) -> Sequence[Record]: ...  # ordered by global_seq, for projection rebuilds
    def projection_rows(self) -> Sequence[Record]: ...
    def run(self, run_id: str) -> Record | None: ...
    def run_stats(self, run_id: str) -> Record | None: ...  # {total, errors, max_attempt, seconds} of request rows
    def ready(self) -> Record: ...  # {"ready": bool, "reason": str, "migrations": [...]}


class Clock(Protocol):
    def now(self) -> datetime: ...  # replay clock for decisions (D6), wall clock only for recorded_at


class IncidentCommand(Protocol):  # driving port: API and UI call this, never the DB
    def dispatch(self, command: Record, actor: Record) -> Record: ...
    def query(self, view: str, params: Record) -> Record: ...
