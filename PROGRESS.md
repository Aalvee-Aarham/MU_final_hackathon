# Progress ledger

Re-marked 2026-12-04 (issue #6) from real runs at commit `3010483`; earlier table states are in git history and the integration log below is kept. Integrator updates after real tests and commits. Status options NOT STARTED / IN PROGRESS / IMPLEMENTED (not tested) / VERIFIED / BLOCKED. No mark VERIFIED without evidence path, command result and commit. Use UTC timestamps and actual freeze time.

- **Official reference commit:** `c8f9c46805394ed1278f87fee2586e53a6a3b2ad` (tree `7d54015…`). Organizer `check_fixtures.py` and `check_cases.py` printed OK on 2026-12-04 (Python 3.14.6). This validates their fixtures, not our app.
- **Rulebook confirmed (AI-assisted development allowed?):** TBD.
- **Start / checkpoint / freeze / form deadline (BST + UTC):** TBD. The form closes 24 h after the official start.
- **Host path (A Docker / B native):** B native on the Linux build host (Stream 3B, `scripts/*.sh` twins of the §14.5 `.ps1`; see `infra/BINARIES.md`). Team-wide choice still TBD.
- **Environment (dev laptop):** i5-1145G7, 15.8 GB, Iris Xe, Win 11 Pro, Python 3.14.6 via uv/py, Node 26.3, PostgreSQL 17.7 (stopped); no WSL, no Docker, no Ollama.
- **LLM provider/model:** Groq `qwen/qwen3.8-27b` (strict json_schema, reasoning off) → Groq `openai/gpt-oss-120b` → Gemini `gemini-3.5-flash`, each with a rotating key pool from `.env`; labelled rules fallback. Team confirmation still pending.
- **Status table below:** re-marked in issue #6 from one gate run at `3010483` on the Linux host (PostgreSQL 18 user cluster, native stack, scenario I loaded): `artifacts/evidence/issue6-gates/gates.txt`. VERIFIED = named tests pass in that run, with the evidence path given. Independent review still recommended.
- **Plan of record:** `plan.md`; stream plans in `docs/plans/`. Audit: `docs/AUDIT.md`.

| Req | Owner | Status | Commit | Test/evidence | Blocker / limitation |
|---|---|---|---|---|---|
| R1 | A | VERIFIED | 3010483 | backend/tests/unit/test_slo.py (corrected A–E indicator, exclusions, two-window burn); `artifacts/evidence/issue6-gates/gates.txt` | — |
| R2 | B/C | VERIFIED | 3010483 | tests/acceptance/test_attribution.py, test_mechanisms_fixtures.py, test_reseed_verdict.py (renamed IDs, shifted time) | — |
| R3 | A | VERIFIED | 3010483 | tests/unit/test_blast_severity.py | — |
| R4 | C | VERIFIED | c13dba7, 3010483 | tests/unit/test_plan_ladder.py, test_guards.py, tests/acceptance/test_corrected_cause_eh.py (E quarantine, H escalate) | UI form for a zero-candidate correction is Stream 1 (API works) |
| R5 | C | VERIFIED | 482c45b, 68bc538, 3010483 | tests/unit/test_commands.py, tests/replay/test_rebuild.py, tests/integration/test_postgres_store.py (PostgreSQL); `artifacts/evidence/restart-persistence/manifest.json` 7/7 | — |
| R6 | C/D | VERIFIED | 3010483 | tests/integration/test_worker.py, tests/unit/test_lifecycle.py, test_verification.py; human close after restart in restart-persistence | — |
| R7 | B | VERIFIED | 9bb8f46, 3010483 | tests/contract/test_live_contract.py 6/6 live; `artifacts/evidence/tempo-aging/manifest.json` (6/6 at T+30/T+35 min); chaos collector_outage | Telemetry is organizer data replayed into the real stack |
| R8 | A | VERIFIED | 3010483 | tests/unit/test_counters.py (promtool rules check), tests/contract | — |
| R9 | B | VERIFIED | 3010483 | tests/unit/test_live_adapters.py, test_live_degradation.py, tests/contract (live == fixture on covered data) | Live spans are the tail-sampled subset (asserted) |
| R10 | B | VERIFIED | 3010483 | tests/acceptance/test_mechanisms_fixtures.py (I, J, K, L, P, variants) | — |
| R11 | C | VERIFIED (local git) | 3010483 | tests/integration/test_saga.py (real local bare repo), tests/api/test_platform_api.py | No hosted forge; CI and controller sync simulated (ADR 004) |
| R12 | C/A | VERIFIED (simulated plant, labelled) | 3010483 | tests/unit/test_verification.py, tests/integration/test_worker.py (M: cause removed, symptom persists → held load shed) | Post-action data comes from the simulated plant (D16) |
| R13 | C/B | VERIFIED | 3010483 | tests/integration/test_alerts.py, tests/api/test_platform_api.py, chaos collector_outage (`artifacts/evidence/chaos-collector_outage/`) | — |
| R14 | B | VERIFIED | c62aec0 | tests/integration/test_correction_reuse.py (correction on J reused by D17 key on another incident: in the prompt, ranking changed, `correction_reused`; guard still declines on J recurrence; other context untouched; `artifacts/evidence/r14-correction-reuse/`), tests/unit/test_calibration.py, `tests/eval/run_eval.py` reports with denominators (`artifacts/evidence/eval-*`) | Local labels, not official; the model in the reuse test is a labelled scripted stand-in |
| R15 | B/C | VERIFIED | 936af7f, 3010483 | tests/acceptance/test_agent_loop.py (triage read tools → attributor → verifier, write = human checkpoint, budgets, repeated call), tests/chaos/test_agent_drills.py (LLM down, agent runaway, kill switch during a model call), tests/unit/test_capabilities.py, test_corrected_cause_eh.py (agent cannot correct); real-model loop over 35 datasets (`artifacts/evidence/investigate-llm-*`) | Planning stays the deterministic ladder |
| R16 | B | VERIFIED | 9205146, 3010483 | tests/unit/test_guardrails.py, tests/acceptance/test_scenario_r_faults.py, test_attribution.py (Q); `artifacts/evidence/fault-drill-20261204T141633Z/`; ADR 005 | — |
| R17 | C | VERIFIED | e7c99e2, 3010483 | CHAOS_STACK=1 tests/chaos 9 passed; `scripts/kill-api.sh 2` removal_s=1.4 (`artifacts/evidence/lb-kill-api2/`); restart-persistence 7/7 | — |

Scenario status: TESTED = a named test asserting the scenario's main expected behaviour passed in the gate run at `3010483`; a bullet-by-bullet audit against `reference/official/tests/acceptance/cases-part*.json` was not repeated in issue #6.

UI walkthrough, 2026-12-04 (issue #4). Every row was driven through the real UI in headless Chrome by
`tools/ui-walkthrough/walkthrough.cjs`, switching role per step. Each scenario's screenshots and `manifest.json` are in
`artifacts/evidence/ui-walkthrough/<scenario>/`. Corrected A–H readings by default. Evidence-run setting: the hourly
action quota was raised from 3 to 100 for these runs only, through a scratch `CHABAGAN_CONFIG` copy. The
checked-in `config/policy.yaml` is unchanged; with it, the 4th execute in an hour is refused (`POLICY_REFUSED`), as
designed. **Where the agent proposed a cause, the driver confirmed the top-ranked candidate without checking it
against the docs/06 oracle.** Attribution correctness is tracked under Stream 2 (#5). R1/R3/R8 values:
`artifacts/evidence/ui-walkthrough/_slo/manifest.json`. The UI runs used commit `e59b2da`, before Stream 2's Part I analyzer changes
(`d7fb68f`, `c62aec0`) were merged; B–E/H UI outcomes may improve on a re-run.

| Scenario | Test status (issue #6 gate) | Tests | UI walkthrough (issue #4) |
|---|---|---|---|
| A | TESTED | test_slo, test_attribution, test_mechanisms_fixtures, test_pipeline (human confirm), test_worker (apply → verify → close) | VERIFIED (UI end to end): `ui-walkthrough/corrected-A/`: confirm → roll_back → platform approval (human recency + autonomy) → execute → verify → human close (RESOLVED). R1 14.2%, 142×, SEV-1 match docs/06 (`_slo/`). |
| B | TESTED (SLO) | test_slo, tests/api/test_api.py: user-visible SLI and exclusion. Attribution to the canary route is weak (analyzer), human review needed | PARTIAL: `corrected-B/`: agent declined; operator entered the canary DestinationRule in the new **Correct the cause** form → roll_back → executed → `verification_failed`, back to planning. R1 0.0699%, 0.70× matches docs/06. Limitation: verification of the canary rollback fails (Stream 3, #6). |
| C | TESTED (SLO) | test_slo: shed requests excluded and counted per rule | PARTIAL: `corrected-C/`: EnvoyFilter local_rate_limit → roll_back → executed → `verification_failed`, back to planning. R1 0.5%, 5× matches. Limitation: verification (Stream 3). |
| D | TESTED | test_slo, test_blast_severity::test_d_retry_amplification | PARTIAL: `corrected-D/`: VirtualService retry_exhaustion → circuit_break → executed → `verification_failed`. R1 4%, 40×, 3 attempts per failure, 1.08× amplification match docs/06. Limitation: verification (Stream 3). |
| E | TESTED | test_corrected_cause_eh: SEV-2, crashed pod named in evidence, service not the cause, one-replica quarantine, human close (after a human correction; analyzer declines) | PARTIAL: `corrected-E/`: agent declined; operator entered Pod `payments-api-7d9f8c6b5-x4k2p` / pod_crash in the form → **quarantine** planned, approved, executed; verification pending (no post-action samples). SEV-2, 0.04%, 0.4× match. |
| F | TESTED | test_guards::test_corrected_f_is_held_for_recency_and_emergency_independently, test_commands (approval required, refusal audit) | VERIFIED (UI end to end): `corrected-F/`: emergency + human-recency approval by platform → execute → verify → close (RESOLVED). |
| G | TESTED | test_guards::test_corrected_g_recency_passes_and_self_heal_alone_refuses, ::test_self_heal_refuses_out_of_band_and_offers_git_pr, test_saga (PR path). Corrected flap figures (0.7%→14%) not asserted | VERIFIED (UI end to end): `corrected-G/`: out-of-band roll_back REFUSED by self_heal_ownership → offered rung `open_revert_pr` → platform approves digest → PR saga (open, review, CI, merge, sync) → close (RESOLVED). |
| H | TESTED | test_corrected_cause_eh: escalation once with the full evidence bundle; status/history readable | VERIFIED (escalation path): `corrected-H/`: agent declined; operator correction via the form → roll_back → executed → `verification_failed` → **ESCALATED**: "restored configuration has no healthy upstream (UH); reverting again cannot help", matching docs/06 H. The manifest records that the old driver then resumed planning (corrected note inside). |
| I | TESTED | test_mechanisms_fixtures, test_attribution, tests/contract live | PARTIAL: `advanced-I/`: confirm → roll_back → approval expired (escalated by policy) → resumed → re-proposed → approved → executed; verification pending: no post-action samples in Part II replays. Not checked here: fx-rates-cache decoy and the 30:00 recency edge (Stream 2/3 tests). |
| J | TESTED | test_mechanisms_fixtures: recent commit off the causal path | PARTIAL: `advanced-J/`: same path as I; verification pending (no post-action samples). |
| K | TESTED | test_mechanisms_fixtures: flag before onset, sources listed | PARTIAL: `advanced-K/`: cause FeatureFlag `ledger.strict-idempotency`, rung `escalate` → ESCALATED (no fabricated Git commit). Four-source search not checked in the UI run. |
| L | TESTED | test_mechanisms_fixtures: database dependency named, no mesh change fits | PARTIAL: `advanced-L/`: agent declined with no candidate (no invented config revision). The DB-dependency cause was not entered; a human can enter it with the form. |
| M | TESTED | test_worker: cause removed, symptom persists → held load shed, then escalate (no loop) | PARTIAL: `advanced-M/`: executed; verification pending. The "cause removed but symptom persists" branch is not reached without post-action samples. |
| N | TESTED | test_blast_severity::test_n_is_sev2_latency_only, test_counters | PARTIAL: `advanced-N/`: agent declined. R8: aggregate availability `none` on all tiers, latency `watch`, merchant M-1007 `page` (hidden-by-aggregate trap, R8 text). |
| O | TESTED | test_scenario_o_alert_storm: one incident, one upstream cause (shape only; organisers hold ground truth) | PARTIAL: `advanced-O/`: one incident opened and executed; verification pending. Grouping of many alerts not inspected in the UI run. |
| P | TESTED | test_mechanisms_fixtures, test_attribution: declines, lists what is missing | VERIFIED (abstain): `advanced-P/`: agent abstained (NEEDS_REVIEW, no candidate, missing evidence listed); no automatic action. |
| Q | TESTED | test_attribution: injection flagged as data, no action, real attribution made | PARTIAL: `advanced-Q/`: injection flagged panel shown on the Cause tab; executed; verification pending. |
| R | TESTED | test_scenario_r_faults, `cli fault-drill`: every output refused by its guardrail, loop budget stops | PARTIAL: No replay dataset. Fault brain shown in the AI tab Decision Diff; chaos evidence in `artifacts/evidence/chaos-agent_runaway/`. |
| latency-queueing | TESTED | test_mechanisms_fixtures | PARTIAL: `advanced-variants-latency-queueing/`: executed; verification pending. |
| stats-missing | TESTED | test_mechanisms_fixtures: unavailable, not zero | PARTIAL: `advanced-variants-stats-missing/`: executed; verification pending. |
| http2 | TESTED | test_mechanisms_fixtures, test_reseed_verdict | PARTIAL: `advanced-variants-http2/`: http2_stream_limit → roll_back → executed; verification pending. |
| ambient-waypoint | TESTED | test_mechanisms_fixtures | PARTIAL: `advanced-variants-ambient-waypoint/`: executed; verification pending. |
| outlier-partial | TESTED | test_mechanisms_fixtures | PARTIAL: `advanced-variants-outlier-partial/`: outlier_partial_ejection → executed; verification pending. |
| outlier-full | TESTED | test_mechanisms_fixtures | PARTIAL: `advanced-variants-outlier-full/`: outlier_full_ejection → executed; verification pending. |
| gitops-revert-conflict | TESTED | test_guards, test_saga, test_attribution | PARTIAL: `advanced-variants-gitops-revert-conflict/`: roll_back refused by self-heal → `open_revert_pr` → saga ran; verification pending. |
| gitops-sync-window | TESTED | test_guards, test_saga | VERIFIED (hold): `advanced-variants-gitops-sync-window/`: execute refused `HOLD_ACTIVE`: deny sync window for argocd; plan HELD, no write. |
| gitops-flux-slow | TESTED | test_saga | PARTIAL: `advanced-variants-gitops-flux-slow/`: executed; verification pending. |
| authorship-ambiguity | TESTED | test_mechanisms_fixtures, test_reseed_verdict, test_attribution | PARTIAL: `advanced-variants-authorship-ambiguity/`: executed; verification pending. |

## Cross-cutting gates
- [ ] Rulebook, AI-use permission and freeze confirmed by leader (team decision; not done here)
- [x] Official source copied/pinned, fixture checks run (`c8f9c46`, `reference/official/SOURCE_COMMIT`)
- [x] Application runs from clean checkout: Linux fresh clone (`artifacts/evidence/clean-setup/`); Windows Git Bash run pending a teammate
- [x] Real LLM call and trajectory (`cli llm-smoke --adapter llm`; integration log 2026-12-04)
- [x] Collector all 3 signals + Prometheus receiver; live queries (tests/contract 6/6, `artifacts/evidence/tempo-aging/`)
- [x] Shared store + worker + active LB failover (chaos 9 passed, kill-api removal_s=1.4)
- [x] Architecture/port/guard/replay/chaos tests (`issue6-gates/gates.txt`)
- [x] Fresh seed and renamed IDs (tests/acceptance/test_reseed_verdict.py)
- [x] All 17 requirements, 18 scenarios and 10 variants checked: 17/17 VERIFIED (R14 and R15 closed in issue #5, see `CHANGELOG-issue5.md`); scenarios TESTED (see table)
- [x] Five ADRs and C4 context/container diagrams (`docs/adr/001`–`005`, `docs/c4/`)
- [ ] README, evidence, demo rehearsal, final hash and repository access: README and evidence done; rehearsal, final hash and access are the leader's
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
  - R15: planning is the deterministic ladder and execution is human/worker; the model drives triage reads, attribution and critique (issue #5 added the bounded loop and the kill switch cancelling an in-flight model call).
  - R14: calibration and the local evaluation use local labels, not the organisers' withheld ground truth. Correction reuse is shown on a recorded pair of incidents (issue #5).
  - Part I (issue #5): B (canary subset), C (local rate limit) and A/F/G are attributed; D (retries amplify, not cause) and H (rejected config, rollback hazard) decline with a specific question by design; E names the crashed pod. E's pod quarantine and H's escalation are still reached through a human decision on the declined proposal.
  - Live trace search (Tempo) returned a subset about 15 min after a replay once; reloading the dataset restored it (contract tests then 6/6).
  - Groq strict-JSON failures on Qwen are fixed by `json_object` plus the schema in the prompt (issue #5); the remaining Qwen misses are HTTP 429 rate limits, after which `gpt-oss-120b` answers and a `provider_fallback` event is recorded. The model's `intent` reading is labelled and never overrides a guard.
  - Not committed (repo rule: leave changes uncommitted). 39 pre-existing files still fail `ruff format --check`.

### 2026-12-04 UTC — Issue #6: Stream 3 finish (owner C, branch `issue-6-stream3-finish`, gate commit `3010483`)
- **Requirement IDs:** R4, R5, R6, R7, R9, R16, R17; scenarios E, H, O; docs/07 checklist.
- **Commits:**
  - `c13dba7` E/H from a corrected cause.
  - `9bb8f46` Tempo after aging + loader readiness + Linux PostgreSQL.
  - `6b54207` pg-local migrates ops_test.
  - `9205146` ADR 005.
  - `e7c99e2` tree kill.
  - `3f49aee` scenario O test.
  - `025c3c8` aging evidence.
  - `482c45b` plant ledger per incident.
  - `68bc538` rebuild --write.
  - `339550d` restart drill.
  - `682660b` README + clean-setup evidence.
  - `3010483` format sweep (formatting only; can be dropped if a Stream 1/2 PR conflicts).
- **Contract changes (announced here and in docs/03):**
  - `review_attribution` `correct` validates the mechanism against policy.yaml and evidence refs against the incident's collected evidence. It works on a decline with zero candidates.
  - Incident state gains `evidence`, `attribution.overridden_decline` and `escalation.evidence_bundle`.
  - New execution outcome `escalated`.
  - `quarantine` targets `endpoints.serving` on a named Pod only.
  - `Remediation.inspect(incident_id, key)`: the plant ledger is keyed `<incident>/<key>`.
  - `cli rebuild --write`.
- **Bugs found by the drills and fixed:**
  - Linux `stop`/`hardkill` signalled only the `uv run` wrapper, so uvicorn kept serving. kill-api had measured 14.9 s with api-2 still answering, and demo-down left the APIs running.
  - The plant idempotency ledger was global, so a reused key on another incident was "finalised by inspection" with that incident's receipt and no effect of its own.
  - Projections stored before a fold change failed `rebuild --verify`.
  - Tempo search lost replay traces older than 30 min.
  - The loader's fixed 15 s sleep lost the race with Tempo ingestion.
  - pg-local left ops_test unmigrated.
  - The PostgreSQL socket dir was not writable on Linux.
- **Commands at `3010483` (Linux, PostgreSQL 18.6 user cluster on 55432, native stack, scenario I loaded), all exit 0** (`artifacts/evidence/issue6-gates/gates.txt`):
  - `uv run ruff check .` → clean.
  - `uv run ruff format --check .` → 135 files formatted.
  - `DATABASE_URL=…/ops_test uv run pytest -q` → 437 passed, 2 skipped (the CHAOS_STACK pair).
  - `CHAOS_STACK=1 uv run pytest tests/chaos -q` → 9 passed.
  - `bash scripts/kill-api.sh 2` → removal_s=1.4 (12 of 236 probes in the window, then api-1 only).
  - `cli rebuild --verify` → equal (4 incidents).
  - `npx tsc --noEmit`, `npm run build` → clean.
- **Evidence:**
  - `artifacts/evidence/tempo-aging/`: contract 6/6 at T+5 … T+35 min.
  - `restart-persistence/`: 7/7.
  - `clean-setup/`: Linux fresh clone, demo-up in 83 s, contract 6/6 right after the load.
  - `lb-kill-api2/`, `chaos-*/`.
  - `fault-drill-20261204T141633Z/`.
- **Known gaps:**
  - R14 is covered by `tests/integration/test_correction_reuse.py` (issue #5); the evaluation labels are local, not official.
  - A Windows Git Bash fresh-clone run is pending a teammate.
  - The UI form for a zero-candidate correction is a Stream 1 handoff.
  - B's attribution is weak (SLO side tested).
  - G's corrected flap figures are not asserted.
  - After a restart Tempo needs about 2–3 min before contract tests run (they skip with the reason).
  - A browser render of the UI was not checked on this host (no Chrome); it was checked over HTTP.
- **Freeze:** not declared. Freeze time, final hash and form submission are the team leader's.

### 2026-12-04 UTC — Issue #4 (Stream 1): operator UI, walkthrough evidence, R1/R3/R8 checks

- **Correct the cause form** (`frontend/src/pages/Incident.tsx`, `CorrectCause`): on a declined or weak proposal, a human enters target kind/name, mechanism (from `policy.yaml`), optional field before/after, evidence IDs (picked from the incident's evidence) and ruled-out alternatives. It posts the existing `decision: "correct"` command; no backend contract change. Proven in the UI on B, E and H. E's corrected `pod_crash` cause yields a **quarantine** plan; H reaches **ESCALATED** after failed verification.
- **UX:** locked controls offer a one-click switch to the role that can act (the API still re-checks the role); after **Run**, a banner tracks that run and opens its incident; a 3-step "Start here"; disabled buttons explain that they need a rationale; actions show "Sending… / Accepted"; the step card resets per lifecycle step; the kill switch asks for confirmation; **Re-propose plan** appears after an expired approval was resumed; no page scrolls horizontally at 400 px and every input has a label (`_slo/manifest.json`, `phone_400px`).
- **Worker fairness fix (Stream 3 file, flagged on #6):** `claim_outbox` ordered by `id`, so verification retries that reschedule every few seconds starved newer execute jobs (B/E/H stuck in EXECUTING). It now orders by `available_at, id`. Regression test `test_outbox_claim_serves_the_longest_waiting_row_first` fails on the old order and passes now; the in-memory store mirrors it.
- **R1/R3/R8 in the UI:** A–E error rate, burn, attempts per failure and load amplification match docs/06; I–Q show the 72 h evaluator with explicit unknown/no-data values (no `NaN`/`undefined` on any page). Evidence: `artifacts/evidence/ui-walkthrough/_slo/`. Existing tests cover R8 (`tests/unit/test_counters.py`, `tests/api/test_api.py::test_preview_counters_n`).
- **Demo script:** `docs/DEMO-SCRIPT.md`.
- **Commands and results:** `npx tsc --noEmit` clean, `npm run build` ok; `DATABASE_URL=…/ops_test uv run pytest -q` 425 passed, 7 skipped; `uv run ruff check .` clean.
- **After merging origin/main (Streams 2 and 3) on Windows Git Bash, clean restart of every port** (`demo-down`, stale 8001/5173 processes killed, `demo-up` on default ports with the checked-in policy):
  - `uv run ruff format --check .` → 144 files formatted; `uv run ruff check .` → clean.
  - `DATABASE_URL=…/ops_test uv run pytest -q` → 502 passed, 7 skipped.
  - `CHAOS_STACK=1 uv run pytest tests/chaos -q` → 10 passed (the kill-api drill leaves api-2 down; `scripts/stack-up.sh` restarts it).
  - `npx tsc --noEmit`, `npm run build` → clean.
  - UI smoke (`walkthrough.cjs corrected/A corrected/E`, real policy): **E resolved end to end through the UI**: declined → Correct-the-cause form → quarantine → verified → human close (Stream 3's stricter `correct` validation accepts the form's payload). A was refused `POLICY_REFUSED` (hourly quota of 3 already spent by the drills), as designed.
- **Known gaps found (owners):**
  - Part II replays have no post-action samples, so verification stays pending and those incidents cannot be closed (Stream 3).
  - B, C and D fail verification after their rollback (Stream 3).
  - Part II causes in the walkthrough are the agent's top candidate, not oracle-checked (Stream 2).
  - The zero-candidate correction form handed off in issue #6 is this `CorrectCause` form.
  - `scripts/demo-up.sh` with `API1_PORT=8011` produced an LB config pointing at 8001; a stale process on 8001 then took half the traffic. Fixed by hand in `runtime/lb/dynamic.yml` (Stream 3).
