# ADR 003: Event store, transactional outbox and idempotency in PostgreSQL

- **Status:** Accepted. The verification notes describe the original run; current PostgreSQL coverage requires an executed disposable-database gate in the maintained testing guide.
- **Requirements:** R4 (safe action), R5 (durable state, restart, replay), R6 (closure audit), statement §12 (validation order), D14 (idempotency)

## Context
The following must survive a process restart and be identical whichever API instance served the request:
- incident state
- approvals
- refusals
- executions
- human corrections

A retried or concurrent request with the same key must take effect once. A side effect (the worker applying an action) must never happen without its recorded decision, and a recorded decision must never be lost without its side effect being queued.

## Decision
- **Event sourcing.**
  - `events(stream_id, version)` is unique.
  - Each command loads its stream, folds it with the pure `domain.incident.fold`, decides, and appends with an expected version in one transaction.
  - A stale version raises `ConcurrencyConflict`, and the command retries up to 3 times on fresh state.
- **Projections.**
  - `incident_view` is written in the same transaction as the events.
  - `ops.entrypoints.cli rebuild --verify` refolds every stream and compares checksums. On a mismatch it reports both checksums and the missing or orphaned rows.
- **Transactional outbox.**
  - Effects are rows in `outbox`, inserted in the same transaction as the event that decided them: `execute_action` for an accepted action, `run_pipeline` for a run.
  - The separate worker is the only consumer.
  - The API returns 202 `queued`. An action is "applied" only when the worker records a receipt (`record_execution`), and recovery only after `record_verification`.
- **Idempotency (D14).**
  - The primary key is `idempotency(scope, key)`, which stores the payload digest, status and result.
  - Validation order follows statement §12:
    1. fields
    2. referenced IDs (404)
    3. the key: same digest → 200 replay plus an `action_replayed` audit event; different digest → 409 `IDEMPOTENCY_KEY_REUSED`
    4. role/approval
    5. state
  - Concurrent same-key requests serialize on the primary key. Exactly one appends `action_accepted` and its outbox row, and the other replays.
- **Refusals.**
  - A refused command is recorded as `action_refused` in its own transaction, so the refusal is auditable but does not consume the idempotency key.
  - Pure input errors (`VALIDATION_ERROR`, `NOT_FOUND`, `DEGRADED_DEPENDENCY`) are not recorded.
- **Control state.**
  - The kill switch and agent flags are versioned rows in `control`, written with optimistic versioning.
  - Their events are on the `control:global` stream.
  - The hourly action quota is an atomic conditional upsert on `action_quota`, in the same transaction as the decision.
- **Fail closed.** If the store is unreachable, the call raises `DEGRADED_DEPENDENCY` (503) and nothing is decided.
- **Migrations.** These are numbered SQL files, applied once each and recorded in `schema_migrations`. `/readyz` is ready only when every file is applied. `002_stream3a_core.sql` adds `schema_migrations`, `events.actor_role` and the indexes.

## Alternatives considered
- **CRUD state rows.** Rejected. They lose prior decisions and corrections, and cannot rebuild or explain history.
- **A message broker (Kafka/NATS) for effects.** Rejected for now. It is a second source of truth needing two-phase commit; the outbox gives atomicity with one dependency.
- **An in-process lock or cache for idempotency.** Rejected. It breaks with two API instances; AGENTS.md forbids process-local truth.

## Consequences and verification
- Verified on the in-memory port test double:
  - `tests/unit/test_commands.py`: replay, conflict, a refusal that doesn't consume the key, concurrent same-key with one effect, restart persistence, rebuild checksum
  - `tests/replay/test_rebuild.py`
  - `tests/api/test_incidents_api.py`
- PostgreSQL behaviour is covered by `tests/integration/test_postgres_store.py`:
  - migrate idempotency
  - atomic append with outbox and rollback
  - version conflict
  - concurrent same-key across two service instances
  - rebuild
  - run rows

  These tests skip without `DATABASE_URL`. To recover, run:
  ```
  DATABASE_URL=postgresql://ops:***@localhost:5432/ops_test uv run python -m ops.entrypoints.cli migrate
  DATABASE_URL=postgresql://ops:***@localhost:5432/ops_test uv run pytest tests/integration -q
  ```
- Cost: commands do read-fold-append on each call. This is fine at incident scale (tens of events per stream). Snapshots are deferred until a stream exceeds about 1k events.
