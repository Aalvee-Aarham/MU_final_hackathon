# Progress ledger — initial state

All statuses are NOT STARTED. This pack contains plans only. Integrator updates after real tests and commits. Status options NOT STARTED / IN PROGRESS / IMPLEMENTED (not tested) / VERIFIED / BLOCKED. No mark VERIFIED without evidence path, command result and commit. Use UTC timestamps and actual freeze time.

- **Official reference commit:** `c8f9c46805394ed1278f87fee2586e53a6a3b2ad` (tree `7d54015…`). Organizer `check_fixtures.py` and `check_cases.py` printed OK on 2026-12-04 (Python 3.14.6). This validates their fixtures, not our app.
- **Rulebook confirmed (AI-assisted development allowed?):** TBD.
- **Start / checkpoint / freeze / form deadline (BST + UTC):** TBD. The form closes 24 h after the official start.
- **Host path (A Docker / B native):** B native on the Linux build host (Stream 3B, `scripts/*.sh` twins of the §14.5 `.ps1`; see `infra/BINARIES.md`). Team-wide choice still TBD.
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
| R6 | C/D | IMPLEMENTED (backend; UI is D) | branch `stream-3-durable-ops` | backend/tests/integration/test_worker.py (verify → human close) | Closure UI is Stream 1 |
| R7 | B | NOT STARTED | — | — | — |
| R8 | A | NOT STARTED | — | — | — |
| R9 | B | NOT STARTED | — | — | — |
| R10 | B | NOT STARTED | — | — | — |
| R11 | C | IMPLEMENTED (local git repo; CI and controller sync simulated) | branch `stream-3-durable-ops` | backend/tests/integration/test_saga.py, tests/api/test_platform_api.py | No hosted git forge; simulated controller (ADR 004) |
| R12 | C/A | IMPLEMENTED (simulated plant, D16 labelled) | branch `stream-3-durable-ops` | backend/tests/unit/test_verification.py, tests/integration/test_worker.py, test_plant.py | Live telemetry windows need the stack |
| R13 | C/B | IMPLEMENTED (spans in memory; export not exercised) | branch `stream-3-durable-ops` | backend/tests/integration/test_alerts.py, tests/api/test_platform_api.py | Collector not installed: tests/chaos/test_stack.py::test_collector_outage BLOCKED |
| R14 | B | NOT STARTED | — | — | — |
| R15 | B | NOT STARTED | — | — | — |
| R16 | B/C | NOT STARTED | — | — | — |
| R17 | C | IMPLEMENTED (in-process drills pass; LB drill BLOCKED) | branch `stream-3-durable-ops` | backend/tests/chaos/test_drills.py, artifacts/evidence/chaos-*/manifest.json | No PostgreSQL/Traefik on host: test_kill_api2 BLOCKED |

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

### 2026-12-04 UTC — Stream 3B: execution, recovery and platform (owner C, branch `stream-3-durable-ops`)
- **Task:** `docs/Arko/stream-3B-execution-recovery-platform.md`, the second half of issue #3. It covers:
  - the outbox worker with lease, inspect-before-apply and guard recheck;
  - the simulated plant (D16);
  - R12 verification and replan routing;
  - the R11 Git PR saga;
  - R13 alerts and telemetry;
  - `/platform/status`;
  - chaos drills, the native-stack scripts, ADR 004 and the C4 docs.
- **Contract changes (announced here before merge):**
  - `domain/ports.py`:
    - New `Transaction` methods: `claim_outbox`, `renew_lease`, `finish_outbox`, `outbox_stats`, `beat`, `heartbeats`, `fire_alert`, `clear_alert`, `alerts`, `notify`.
    - New `TransactionalStore.run_stats`.
    - New protocols `Plant`, `GitOps` and `Telemetry`.
  - Migration `backend/migrations/003_stream3b_worker.sql` (coordinator review requested). It adds the `notifications` table and the partial unique index `alerts_one_firing`.
  - New event `pr_reviewed`. New capabilities `record_saga_step` (system) and `review_pr` (platform).
  - New outbox kinds `verify_action` and `saga_step`. `record_verification` accepts `route` / `route_reason`; `route=escalate` escalates.
  - Guard `sync_window`: during a deny window the git channel now passes and the sync is held. Out-of-band changes are still HOLD.
  - New routes `POST /incidents/{id}/actions/{action_id}/pr-review` (platform only) and `GET /platform/status`.
  - New dependencies `opentelemetry-sdk` and `opentelemetry-exporter-otlp-proto-http`.
- **Commands (run in `backend/`), all exit 0:**
  - `uv run ruff check .` → no issues.
  - `uv run pytest -q` → 235 passed, 12 skipped. All 12 skips are BLOCKED items, listed below.
- **Evidence:**
  - `artifacts/evidence/chaos-{worker_before_dispatch,worker_after_dispatch,kill_switch_mid_run,db_down,same_key_on_two_apis_one_effect}/manifest.json`, each labelled `simulated`.
  - Design: `docs/adr/004-gitops-safe-remediation.md`, `docs/c4/context.md`, `docs/c4/container.md`.
- **BLOCKED — PostgreSQL (8 tests).** These include 50 concurrent appends, outbox claim/reclaim, and one firing alert per name. To recover:
  `DATABASE_URL=postgresql://ops:ops@localhost:5432/ops_test uv run pytest tests/integration/test_postgres_store.py -q`
- **BLOCKED — stack drills (`tests/chaos/test_stack.py`).**
  - `test_kill_api2` and `test_collector_outage` need Traefik, the Collector and PostgreSQL. None is installed on this host (`infra/BINARIES.md`). To recover: `scripts/stack-up.sh`, then `CHAOS_STACK=1 uv run pytest tests/chaos -q`. The LB removal time is not measured yet.
  - `test_llm_down` and `test_agent_runaway` also need Stream 2.
- **Known gaps:**
  - The plant, CI and controller sync are simulated models; real git is used.
  - `infra/compose.override.yml` (Path A) was not written, because no Docker daemon is available to test it.
  - The unowned formatter-only changes (`slo.py`, `lifecycle.py`, `compact.py`, `config_yaml.py`, `paths.py`) are still not committed.
- **Next dependency:**
  - Stream 1 UI for `/platform/status`, the SIMULATED badge and the PR review.
  - Stream 2 for the reasoning loop and the LLM chaos drills.
  - The coordinator, to approve migration 003.


### 2026-12-04 UTC — Stream 3 verification self-check (owner C, branch `stream-3-durable-ops`)
- **Task:** ran `docs/Arko/stream-3-verification-checklist.md` as a builder self-check. Results are in `docs/Arko/stream-3-verification-report.md`. Independent review and sign-off are still required.
- **Changes made:**
  - `ruff format` on the 30 Stream 3 files.
  - A scenario ID removed from a git-adapter docstring.
  - 3 tests added for coverage gaps:
    - 3.1: two workers over 20 rows.
    - 4.6: a 200 from the effect is not recovery.
    - 5.12: a worker killed between the branch and PR steps.
- **Commands (in `backend/`):**
  - `uv run ruff check .` → exit 0.
  - `uv run pytest -q` → 238 passed, 12 skipped (BLOCKED: PostgreSQL ×8, stack ×4).
- **Evidence:** `artifacts/evidence/stream3-verification/`.
- **FAIL:**
  - 0.1: unowned formatter-only edits keep the tree dirty.
  - 0.2: `tests/architecture/test_domain_imports.py` and `tests/unit/test_slo.py` (base app) are not format-clean.
- **BLOCKED:** PostgreSQL, the LB/Collector drills, the UI rows and the Stream 2 rows (see the report summary).
