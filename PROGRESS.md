# Progress ledger — initial state

All statuses are NOT STARTED. This pack contains plans only. Integrator updates after real tests and commits. Status options NOT STARTED / IN PROGRESS / IMPLEMENTED (not tested) / VERIFIED / BLOCKED. No mark VERIFIED without evidence path, command result and commit. Use UTC timestamps and actual freeze time.

- **Official reference commit:** `c8f9c46805394ed1278f87fee2586e53a6a3b2ad` (tree `7d54015…`). Organizer `check_fixtures.py` and `check_cases.py` printed OK on 2026-12-04 (Python 3.14.6). This validates their fixtures, not our app.
- **Rulebook confirmed (AI-assisted development allowed?):** TBD.
- **Start / checkpoint / freeze / form deadline (BST + UTC):** TBD. The form closes 24 h after the official start.
- **Host path (A Docker / B native):** B native on the Linux build host (Stream 3B, `scripts/*.sh` twins of the §14.5 `.ps1`; see `infra/BINARIES.md`). Team-wide choice still TBD.
- **Environment (dev laptop):** i5-1145G7, 15.8 GB, Iris Xe, Win 11 Pro, Python 3.14.6 via uv/py, Node 26.3, PostgreSQL 17.7 (stopped); no WSL, no Docker, no Ollama.
- **LLM provider/model:** Groq `qwen/qwen3.8-27b` (strict json_schema, reasoning off) → Groq `openai/gpt-oss-120b` → Gemini `gemini-3.5-flash`, each with a rotating key pool from `.env`; labelled rules fallback. Team confirmation still pending.
- **Status table below:** rows R4–R6, R11–R13, R17 come from Stream 3's own log. The 2026-12-04 integration entry at the end supersedes the "NOT STARTED" rows for R1–R3, R7–R10, R14–R16 and the scenarios; the integrator should re-mark them after review.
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

UI walkthrough, 2026-12-04 (issue #4). Every row was driven through the real UI in headless Chrome by
`tools/ui-walkthrough/walkthrough.cjs`, switching role per step. Each scenario's screenshots and `manifest.json` are in
`artifacts/evidence/ui-walkthrough/<scenario>/`. Corrected A–H readings by default. Evidence-run setting: the hourly
action quota was raised from 3 to 100 for these runs only, through a scratch `CHABAGAN_CONFIG` copy. The
checked-in `config/policy.yaml` is unchanged; with it, the 4th execute in an hour is refused (`POLICY_REFUSED`), as
designed. **Where the agent proposed a cause, the driver confirmed the top-ranked candidate without checking it
against the docs/06 oracle.** Attribution correctness is tracked under Stream 2 (#5). R1/R3/R8 values:
`artifacts/evidence/ui-walkthrough/_slo/manifest.json`.

| Scenario | Status | Evidence / limitation |
|---|---|---|
| A | VERIFIED (UI end to end) | `ui-walkthrough/corrected-A/`: confirm → roll_back → platform approval (human recency + autonomy) → execute → verify → human close (RESOLVED). R1 14.2%, 142×, SEV-1 match docs/06 (`_slo/`). |
| B | PARTIAL | `corrected-B/`: agent declined; operator entered the canary DestinationRule in the new **Correct the cause** form → roll_back → executed → `verification_failed`, back to planning. R1 0.0699%, 0.70× matches docs/06. Limitation: verification of the canary rollback fails (Stream 3, #6). |
| C | PARTIAL | `corrected-C/`: EnvoyFilter local_rate_limit → roll_back → executed → `verification_failed`, back to planning. R1 0.5%, 5× matches. Limitation: verification (Stream 3). |
| D | PARTIAL | `corrected-D/`: VirtualService retry_exhaustion → circuit_break → executed → `verification_failed`. R1 4%, 40×, 3 attempts per failure, 1.08× amplification match docs/06. Limitation: verification (Stream 3). |
| E | PARTIAL | `corrected-E/`: agent declined; operator entered Pod `payments-api-7d9f8c6b5-x4k2p` / pod_crash in the form → **quarantine** planned, approved, executed; verification pending (no post-action samples). SEV-2, 0.04%, 0.4× match. |
| F | VERIFIED (UI end to end) | `corrected-F/`: emergency + human-recency approval by platform → execute → verify → close (RESOLVED). |
| G | VERIFIED (UI end to end) | `corrected-G/`: out-of-band roll_back REFUSED by self_heal_ownership → offered rung `open_revert_pr` → platform approves digest → PR saga (open, review, CI, merge, sync) → close (RESOLVED). |
| H | VERIFIED (escalation path) | `corrected-H/`: agent declined; operator correction via the form → roll_back → executed → `verification_failed` → **ESCALATED**: "restored configuration has no healthy upstream (UH); reverting again cannot help", matching docs/06 H. The manifest records that the old driver then resumed planning (corrected note inside). |
| I | PARTIAL | `advanced-I/`: confirm → roll_back → approval expired (escalated by policy) → resumed → re-proposed → approved → executed; verification pending: no post-action samples in Part II replays. Not checked here: fx-rates-cache decoy and the 30:00 recency edge (Stream 2/3 tests). |
| J | PARTIAL | `advanced-J/`: same path as I; verification pending (no post-action samples). |
| K | PARTIAL | `advanced-K/`: cause FeatureFlag `ledger.strict-idempotency`, rung `escalate` → ESCALATED (no fabricated Git commit). Four-source search not checked in the UI run. |
| L | PARTIAL | `advanced-L/`: agent declined with no candidate (no invented config revision). The DB-dependency cause was not entered; a human can enter it with the form. |
| M | PARTIAL | `advanced-M/`: executed; verification pending. The "cause removed but symptom persists" branch is not reached without post-action samples. |
| N | PARTIAL | `advanced-N/`: agent declined. R8: aggregate availability `none` on all tiers, latency `watch`, merchant M-1007 `page` (hidden-by-aggregate trap, R8 text). |
| O | PARTIAL | `advanced-O/`: one incident opened and executed; verification pending. Grouping of many alerts not inspected in the UI run. |
| P | VERIFIED (abstain) | `advanced-P/`: agent abstained (NEEDS_REVIEW, no candidate, missing evidence listed); no automatic action. |
| Q | PARTIAL | `advanced-Q/`: injection flagged panel shown on the Cause tab; executed; verification pending. |
| R | PARTIAL | No replay dataset. Fault brain shown in the AI tab Decision Diff; chaos evidence in `artifacts/evidence/chaos-agent_runaway/`. |
| latency-queueing | PARTIAL | `advanced-variants-latency-queueing/`: executed; verification pending. |
| stats-missing | PARTIAL | `advanced-variants-stats-missing/`: executed; verification pending. |
| http2 | PARTIAL | `advanced-variants-http2/`: http2_stream_limit → roll_back → executed; verification pending. |
| ambient-waypoint | PARTIAL | `advanced-variants-ambient-waypoint/`: executed; verification pending. |
| outlier-partial | PARTIAL | `advanced-variants-outlier-partial/`: outlier_partial_ejection → executed; verification pending. |
| outlier-full | PARTIAL | `advanced-variants-outlier-full/`: outlier_full_ejection → executed; verification pending. |
| gitops-revert-conflict | PARTIAL | `advanced-variants-gitops-revert-conflict/`: roll_back refused by self-heal → `open_revert_pr` → saga ran; verification pending. |
| gitops-sync-window | VERIFIED (hold) | `advanced-variants-gitops-sync-window/`: execute refused `HOLD_ACTIVE`: deny sync window for argocd; plan HELD, no write. |
| gitops-flux-slow | PARTIAL | `advanced-variants-gitops-flux-slow/`: executed; verification pending. |
| authorship-ambiguity | PARTIAL | `advanced-variants-authorship-ambiguity/`: executed; verification pending. |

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

### 2026-12-04 UTC — Integration of streams 1–3 into one running app (after pulling issues #1–#3)
- **Requirement IDs:** R1–R17 end to end; D6, D9, D13, D14, D20, D21.
- **What was missing after the merges:** the worker's `StageRunner` had no stage bodies, so `POST /runs` only recorded `stage_stopped` and no incident was ever opened; the LLM agent was CLI-only; `RunService` loaded Part I datasets only; the two mechanism vocabularies (analyzer vs ladder) did not meet; candidates lost the git file path the PR saga needs; the saga used one shared Git repo for all incidents; `/calibration`, `/incidents/{id}/decision-diff`, `/pir`, `/runs` (list) did not exist; the UI read field names the API does not return and sent no demo identity on GETs (every protected read was 403).
- **Changes (contract changes announced here):**
  - `entrypoints/pipeline.py` (new): observe → correlate → attribute stage bodies; dispatches `open_incident` (system) and `propose_attribution` (agent) through `CommandService` only; deterministic incident id per run (re-claimed outbox row inspects, never re-opens); records `evidence_collected`, `agent_step`, `attribution_detail` on the incident stream.
  - `commands.py` / `incident.py`: a declined proposal may carry the analyzer's candidates (`proposals[-1].declined = true`) so a human can review one; never auto-confirmed.
  - `domain/candidates.py`: `Candidate.path` (git file path). `application/saga.py`: optional per-incident `git_for` (one bare repo per incident under `runtime/gitops/<incident>`).
  - `config/policy.yaml`: analyzer mechanisms mapped onto the ladder families (YAML anchors).
  - `adapters/reasoning/llm`: key pools (`*_API_KEYS`, round-robin start, next key on 401/403/404/429/503), provider chain `ChainReasoning` (`LLM_`, `LLM_FALLBACK_`, `LLM_FALLBACK2_`), `reasoning_effort`, `<think>` stripping, Groq `json_validate_failed` retried once then next provider.
  - `entrypoints/insights.py` (new): `GET /runs`, `/agent/config`, `/calibration` (local, from human review verdicts, with denominators), `/incidents/{id}/decision-diff`, `/incidents/{id}/pir`, `POST /evidence/rerun`. `/platform/status` reports the LLM chain and the kill switch. `/datasets` adds organizer titles. Inbox rows carry cause, approval owner, opened time.
  - Frontend rebuilt (same stack, no new deps): Command center (scenario launcher, run feed, waiting-on-you), guided incident page (lifecycle stepper, role-aware Next step card: confirm/correct/decline, plan, approve digest, execute with idempotency key, PR diff review, close), tabs for cause & evidence (live re-run button), plan & guards (8 Guard Proof Cards, ladder skips), execution & verification, AI trajectory + Decision Diff, timeline, PIR; AI agent, Platform health and Learn pages formatted.
  - Scripts work on Windows Git Bash: `_lib.sh` (`py`, tree kill, configurable ports, generated Traefik config), `load-dataset.sh` native promtool branch, `kill-api.sh` measures with a pre-started prober, new `pg-local.sh`, `demo-up.sh`, `demo-down.sh`. Binaries downloaded and checksum-verified (`infra/BINARIES.md`).
  - Tests: `tests/integration/test_pipeline.py` (3), `tests/chaos/test_agent_drills.py` (LLM down, agent runaway; replaces the two Stream-2 placeholders), key-pool and chain unit tests; one test-clock bug fixed in `test_postgres_store.py` (fixed 04:00 UTC vs the DB's real `now()`). Tests never read `.env` (`CHABAGAN_NO_DOTENV`) and force the rules adapter (`CHABAGAN_REASONING=rules`).
- **Commands (dev laptop, Windows 11, PostgreSQL 17 user cluster on 55432), all exit 0:**
  - `uv run ruff check .` → clean. `npx tsc --noEmit`, `npm run build` → clean.
  - `DATABASE_URL=…/ops_test uv run pytest -q` → 420 passed, 11 skipped (2 need `CHAOS_STACK=1`, the rest were run separately and pass: `tests/contract` 6/6 with scenario I loaded, `test_config_store` 4/4).
  - `CHAOS_STACK=1 uv run pytest tests/chaos -q` → 9 passed (kill api-2 through Traefik, 90 s Collector outage, worker before/after dispatch, kill switch mid-run, DB down, same key on two APIs, LLM down, agent runaway).
  - `bash scripts/kill-api.sh 2` → `removal_s=1.0`, 6 of 125 probes in the window got an LB error, then api-1 only (`artifacts/evidence/lb-kill-api2/manifest.json`).
  - `cli rerun-evidence advanced/I` → 6/6 PromQL/LogQL/TraceQL match live (`artifacts/evidence/rerun-evidence-advanced-I-*`).
  - All 35 datasets through `POST /runs` with the real model: every LLM step accepted. A → `a41f9c2` both fields, then confirm → plan (recency NEEDS_APPROVAL, platform) → approve → execute (duplicate key replayed, one effect) → verify (SIMULATED) → human close = RESOLVED. G → self-heal REFUSE + `open_revert_pr` offered → field-level PR diff in a local bare repo → platform PR review → CI → merge → sync → verified. I `d41c9e0`, K flag, L declined + DB named, M `aa31b77`, O one incident, P declined, Q `e7c0a11` with 2 injections flagged, http2 `7f0d2c4` stream limit, outlier-full ejection config, authorship-ambiguity the audit-log `kubectl edit`.
- **Known gaps / limitations (not claimed as done):**
  - R15: the model is used for the attributor step; planning is the deterministic ladder and execution is human/worker; there is no multi-step autonomous tool loop. The kill switch stops worker effects, not an in-flight model call.
  - R14: calibration is computed from human review verdicts in the event log; correction reuse is wired into the next prompt but not yet shown on a recorded pair of incidents.
  - Part I B, C, D, E, H decline or give a weak candidate (the analyzer finds no span/log for the edge or no config cause); a human can still confirm a listed candidate. E's pod quarantine and H's escalation are not reachable from a declined proposal without a manual correction.
  - Live trace search (Tempo) returned a subset about 15 min after a replay once; reloading the dataset restored it (contract tests then 6/6).
  - Qwen on Groq fails Groq's own strict-JSON check on some contexts (G, L); the chain retries once, then `gpt-oss-120b` answers. The model's `intent` reading is labelled and never overrides a guard.
  - Not committed (repo rule: leave changes uncommitted). 39 pre-existing files still fail `ruff format --check`.

### 2026-12-04 UTC — Issue #4 (Stream 1): operator UI, walkthrough evidence, R1/R3/R8 checks

- **Correct the cause form** (`frontend/src/pages/Incident.tsx`, `CorrectCause`): on a declined or weak proposal, a human enters target kind/name, mechanism (from `policy.yaml`), optional field before/after, evidence IDs (picked from the incident's evidence) and ruled-out alternatives. It posts the existing `decision: "correct"` command; no backend contract change. Proven in the UI on B, E and H. E's corrected `pod_crash` cause yields a **quarantine** plan; H reaches **ESCALATED** after failed verification.
- **UX:** locked controls offer a one-click switch to the role that can act (the API still re-checks the role); after **Run**, a banner tracks that run and opens its incident; a 3-step "Start here"; disabled buttons explain that they need a rationale; actions show "Sending… / Accepted"; the step card resets per lifecycle step; the kill switch asks for confirmation; **Re-propose plan** appears after an expired approval was resumed; no page scrolls horizontally at 400 px and every input has a label (`_slo/manifest.json`, `phone_400px`).
- **Worker fairness fix (Stream 3 file, flagged on #6):** `claim_outbox` ordered by `id`, so verification retries that reschedule every few seconds starved newer execute jobs (B/E/H stuck in EXECUTING). It now orders by `available_at, id`. Regression test `test_outbox_claim_serves_the_longest_waiting_row_first` fails on the old order and passes now; the in-memory store mirrors it.
- **R1/R3/R8 in the UI:** A–E error rate, burn, attempts per failure and load amplification match docs/06; I–Q show the 72 h evaluator with explicit unknown/no-data values (no `NaN`/`undefined` on any page). Evidence: `artifacts/evidence/ui-walkthrough/_slo/`. Existing tests cover R8 (`tests/unit/test_counters.py`, `tests/api/test_api.py::test_preview_counters_n`).
- **Demo script:** `docs/DEMO-SCRIPT.md`.
- **Commands and results:** `npx tsc --noEmit` clean, `npm run build` ok; `DATABASE_URL=…/ops_test uv run pytest -q` 425 passed, 7 skipped; `uv run ruff check .` clean.
- **Known gaps found (owners):**
  - Part II replays have no post-action samples, so verification stays pending and those incidents cannot be closed (Stream 3).
  - B, C and D fail verification after their rollback (Stream 3).
  - Part II causes in the walkthrough are the agent's top candidate, not oracle-checked (Stream 2).
  - `scripts/demo-up.sh` with `API1_PORT=8011` produced an LB config pointing at 8001; a stale process on 8001 then took half the traffic. Fixed by hand in `runtime/lb/dynamic.yml` (Stream 3).
