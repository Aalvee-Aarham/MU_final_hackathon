# Progress ledger — initial state

All statuses are NOT STARTED. This pack contains plans only. Integrator updates after real tests and commits. Status options NOT STARTED / IN PROGRESS / IMPLEMENTED (not tested) / VERIFIED / BLOCKED. No mark VERIFIED without evidence path, command result and commit. Use UTC timestamps and actual freeze time.

- **Official reference commit:** `c8f9c46805394ed1278f87fee2586e53a6a3b2ad` (tree `7d54015…`). Organizer `check_fixtures.py` and `check_cases.py` printed OK on 2026-12-04 (Python 3.14.6). This validates their fixtures, not our app.
- **Rulebook confirmed (AI-assisted development allowed?):** TBD.
- **Start / checkpoint / freeze / form deadline (BST + UTC):** TBD. The form closes 24 h after the official start.
- **Host path (A Docker / B native):** TBD.
- **Environment (dev laptop):** i5-1145G7, 15.8 GB, Iris Xe, Win 11 Pro, Python 3.14.6 via uv/py, Node 26.3, PostgreSQL 17.7 (stopped); no WSL, no Docker, no Ollama.
- **LLM provider/model:** TBD.
- **Plan of record:** `plan.md`; stream plans in `docs/plans/`. Audit: `docs/AUDIT.md`.

| Req | Owner | Status | Commit | Test/evidence | Blocker |
|---|---|---|---|---|---|
| R1 | A | NOT STARTED | — | — | — |
| R2 | B/C | NOT STARTED | — | — | — |
| R3 | A | NOT STARTED | — | — | — |
| R4 | C | IMPLEMENTED (not tested against PostgreSQL) | branch `stream-3-durable-ops` | backend/tests/unit/test_commands.py, test_guards.py, tests/api/test_incidents_api.py, tests/replay/test_rebuild.py | Live executor/worker is Stream 3B |
| R5 | C | IMPLEMENTED (not tested against PostgreSQL) | branch `stream-3-durable-ops` | tests/unit/test_commands.py, tests/replay/test_rebuild.py; tests/integration/test_postgres_store.py SKIPPED | No PostgreSQL in dev env; worker/LB/failover are Stream 3B |
| R6 | C/D | NOT STARTED | — | — | — |
| R7 | B | NOT STARTED | — | — | — |
| R8 | A | NOT STARTED | — | — | — |
| R9 | B | NOT STARTED | — | — | — |
| R10 | B | NOT STARTED | — | — | — |
| R11 | C | NOT STARTED | — | — | — |
| R12 | C/A | NOT STARTED | — | — | — |
| R13 | C/B | NOT STARTED | — | — | — |
| R14 | B | NOT STARTED | — | — | — |
| R15 | B | NOT STARTED | — | — | — |
| R16 | B/C | NOT STARTED | — | — | — |
| R17 | C | NOT STARTED | — | — | — |

| Scenario | Status | Evidence / limitation |
|---|---|---|
| A | NOT STARTED | — |
| B | NOT STARTED | — |
| C | NOT STARTED | — |
| D | NOT STARTED | — |
| E | NOT STARTED | — |
| F | NOT STARTED | — |
| G | NOT STARTED | — |
| H | NOT STARTED | — |
| I | NOT STARTED | — |
| J | NOT STARTED | — |
| K | NOT STARTED | — |
| L | NOT STARTED | — |
| M | NOT STARTED | — |
| N | NOT STARTED | — |
| O | NOT STARTED | — |
| P | NOT STARTED | — |
| Q | NOT STARTED | — |
| R | NOT STARTED | — |
| latency-queueing | NOT STARTED | — |
| stats-missing | NOT STARTED | — |
| http2 | NOT STARTED | — |
| ambient-waypoint | NOT STARTED | — |
| outlier-partial | NOT STARTED | — |
| outlier-full | NOT STARTED | — |
| gitops-revert-conflict | NOT STARTED | — |
| gitops-sync-window | NOT STARTED | — |
| gitops-flux-slow | NOT STARTED | — |
| authorship-ambiguity | NOT STARTED | — |

## Cross-cutting gates
- [ ] Rulebook, AI-use permission and freeze confirmed by leader
- [ ] Official source copied/pinned, fixture checks run
- [ ] Application runs from clean checkout
- [ ] Real LLM call and trajectory
- [ ] Collector all 3 signals + Prometheus receiver; live queries
- [ ] Shared store + worker + active LB failover
- [ ] Architecture/port/guard/replay/chaos tests
- [ ] Fresh seed and renamed IDs
- [ ] All 17 requirements, 18 scenarios and 10 variants checked
- [ ] Five ADRs and C4 context/container diagrams
- [ ] README, evidence, demo rehearsal, final hash and repository access
- [ ] Team leader submission before deadline; freeze respected

## Integration log
Add timestamp, owner, task, branch/commit, test command and status, evidence file, next step. Preserve previous entries.

### 2026-12-04 UTC — Stream 3A durable core and safety (owner C, branch `stream-3-durable-ops`)
- **Task:** `docs/Arko/stream-3A-durable-core-and-safety.md`, the first half of issue #3. It covers the event store, transactional outbox, idempotency, the guard chain, the action ladder, the capability matrix, the lifecycle fold, the durable incident API and the CLI.
- **Contract changes (announced here before merge):**
  - `domain/ports.py`: new `Transaction` and `TransactionalStore` protocols.
  - `domain/errors.py`: new error codes `PLAN_SUPERSEDED`, `HOLD_ACTIVE` and `POLICY_REFUSED` (all 409), plus the `ConcurrencyConflict` exception.
  - `domain/events.py`: new event types `action_accepted`, `change_observed`, `verification_pending`, `incident_resumed`, `control_flag_changed` and `run_started`.
  - `config/policy.yaml`: each rung gets a `channel`; new `mechanisms`, `mesh_kinds` and `approvals.valid_minutes` keys.
  - Migration `backend/migrations/002_stream3a_core.sql` (coordinator review requested): adds `schema_migrations`, the `events.actor_role` column and indexes.
  - New HTTP routes under `/incidents`, `/history`, `/runs` and `/control`. They accept human demo roles only. The agent and system roles act through `CommandService.dispatch` in the worker.
- **Commands (run in `backend/`), all exit 0:**
  - `uv run ruff check .` → All checks passed.
  - `uv run pytest -q` → 177 passed, 5 skipped.
- **Evidence:** the test files listed in the R4/R5 rows; the design is in `docs/adr/001-hexagonal-core.md` and `docs/adr/003-event-store-outbox-idempotency.md`.
- **BLOCKED — PostgreSQL integration coverage.** No database is running in the dev environment, so the 5 tests in `tests/integration/test_postgres_store.py` skip. To recover:
  ```
  DATABASE_URL=postgresql://ops:ops@localhost:5432/ops_test uv run python -m ops.entrypoints.cli migrate
  DATABASE_URL=postgresql://ops:ops@localhost:5432/ops_test uv run pytest tests/integration -q
  ```
- **Known gaps:**
  - Concurrency is verified on the in-memory port double (RLock-serialized), not yet on PostgreSQL row locks.
  - No worker consumes the outbox yet (Stream 3B).
  - Unowned files `slo.py`, `lifecycle.py`, `compact.py`, `config_yaml.py` and `paths.py` have formatter-only changes in the working tree. They are not committed.
- **Next dependency:** Stream 3B (worker/outbox relay, executor with dry-run and a receipt, LB failover, chaos tests) on these ports.
