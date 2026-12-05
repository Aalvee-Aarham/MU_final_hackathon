# Stream 3 Verification Report: builder self-check (issue #3)

This fills in [the Stream 3 verification checklist](stream-3-verification-checklist.md) row by row. Each row answers whether that item is done, and how we know.

> **This is a builder self-check, not the independent review.** The checklist requires a reviewer who did not write the code, so §12 sign-off stays blank and the checklist itself is left unfilled for that reviewer. Re-run every check rather than trusting this file.

## Run details

| | |
|---|---|
| Host | Linux, Python 3.14.7, git 2.53. No PostgreSQL, Docker, Traefik, otelcol, Prometheus, Tempo or Loki (`infra/BINARIES.md`) |
| Code | branch `stream-3-durable-ops`, 3A `95b782a`, 3B `98e1f54` + this verification commit |
| Date | 2026-12-04 (UTC) |
| Full suite | `cd backend && uv run pytest -q` → exit 0, **238 passed, 12 skipped**. Every skip is BLOCKED: 8 need PostgreSQL, 4 need the running stack |
| Evidence | `artifacts/evidence/stream3-verification/` holds `00-preconditions.log`, `01-headers-readyz.log`, `02-pytest-full.log` (every test id with its outcome) and `03-red-flags.log`. Chaos manifests are in `artifacts/evidence/chaos-*/manifest.json` |

## Result labels

| Label | Meaning |
|---|---|
| **PASS** | A real test or command ran and gave the expected result. |
| **PASS (port)** | Same, but on the in-memory store port and in-process services, not PostgreSQL or separate processes. |
| **PARTIAL** | Some of the row is proven; the rest is named. |
| **BLOCKED** | It can't run here. The reason and the recovery step are given. |
| **FAIL** | It ran and did not meet the expectation. |

## Summary

**What PASSes:**
- Everything that can run on this host, apart from 0.1 and 0.2 below.

**Fails:**
- **0.1:** the working tree is not clean. Five unowned files have formatter-only edits.
- **0.2:** two unowned test files are not `ruff format`-clean.
- Both are owner decisions; nothing here hides them.

**BLOCKED, by what is missing:**

| Missing | Rows | Recover with |
|---|---|---|
| PostgreSQL | 0.3, 1.1 (PostgreSQL part), 1.8 (COPY count), 3.5 (stopping a real PostgreSQL) | `DATABASE_URL=… uv run pytest tests/integration/test_postgres_store.py -q` |
| Running stack (Traefik, Collector, telemetry backends) | 3.6, 3.7, 3.9 (live POST), 4.4 (Prometheus part), 6.1–6.3, 6.8, 7.1 | `scripts/stack-up.sh`, then `CHAOS_STACK=1 uv run pytest tests/chaos -q` |
| UI (Stream 1) | 4.3 (badge), 5.13, 6.10 | — |
| Stream 2 | 6.8 (LLM part) and 7.1 (LLM down) | — |
| Gate times, team channel, freeze | 8.3, 8.4, §10 | — |

---

## 0. Preconditions

| # | Result | Evidence / note |
|---|---|---|
| 0.1 | **FAIL** | `uv sync` exits 0. `git status` is not clean: `slo.py`, `lifecycle.py`, `compact.py`, `config_yaml.py` and `paths.py` have formatter-only edits from another owner. They were deliberately not committed; the owner decides. (`00-preconditions.log`) |
| 0.2 | **FAIL** | `ruff check .` exits 0. `ruff format --check .` reports 2 files: `tests/architecture/test_domain_imports.py` and `tests/unit/test_slo.py`, both from the base-app commit `16ef2b0`, not Stream 3. All 30 Stream 3 files are now format-clean. |
| 0.3 | **BLOCKED** | No PostgreSQL on this host. Migrations 001–003 are applied in tests only through the memory port. |
| 0.4 | **PASS** | `PROGRESS.md` says: Path B native on Linux, with `scripts/*.sh` twins. The team-wide choice is still TBD. |
| 0.5 | **PASS** (one note) | After this commit the only matches are `api.py:112,119`, the `Query("corrected/A")` default dataset of the base-app `/services` and `/preview/slo` routes. That is fixture-adapter input selection, which AGENTS.md allows, not decision logic; the UI always passes `dataset`. It is left for its owner. The one Stream 3 hit (a `CHG-2207` mention in a git-adapter docstring) was removed. |
| 0.6 | **PASS** | `uv run pytest tests/architecture -q` → 3 passed, including `test_check_catches_a_planted_violation`. |
| 0.7 | **PASS** | `git log` shows small, separate 3A and 3B commits. The secret-pattern scan of `git log -p` finds nothing. The reflog has no forced update. |

## 1. Store, idempotency, lifecycle, API spine (3A)

| # | Result | Evidence |
|---|---|---|
| 1.1 | **PASS (port)** / PostgreSQL **BLOCKED** | `unit/test_commands.py` (append and outbox in one tx), `replay/test_rebuild.py`. The PostgreSQL version is `test_postgres_store.py::test_append_is_atomic_with_its_outbox_row`, skipped. |
| 1.2 | **PASS (port)** / PostgreSQL **BLOCKED** | `test_concurrent_same_key_on_two_api_instances_applies_once`. On PostgreSQL: `test_stale_expected_version_conflicts` and the new `test_fifty_concurrent_appends_get_versions_one_to_fifty`, both skipped. |
| 1.3 | **PASS** | `test_same_key_same_payload_replays_without_a_second_effect`, which asserts `action_replayed`; also `api/test_incidents_api.py::test_full_http_slice`. |
| 1.4 | **PASS** | `test_same_key_different_payload_conflicts` (409 `IDEMPOTENCY_KEY_REUSED`, `action_refused` stored). |
| 1.5 | **PASS** | `test_replay_after_resolution_returns_the_original_not_a_transition_error` |
| 1.6 | **PASS** | `unit/test_commands.py::test_validation_order`. There is no separate `test_validation_order.py`; the test lives in `test_commands.py`. |
| 1.7 | **PASS** | `unit/test_capabilities.py` (every matrix cell; the agent can never approve or close), `api/test_incidents_api.py::test_identity_is_required_and_human_only`, `test_manager_reads_but_cannot_act` |
| 1.8 | **PARTIAL** | `test_runs_store_the_dataset_and_refuse_live_or_unknown`: POST returns 202 and `request_rows > 0`. The exact 30,000-row `COPY` count is `test_postgres_store.py::test_run_rows_are_stored`, BLOCKED. |
| 1.9 | **PASS (port)** | `test_history_survives_a_restart` builds new services on the same store and finds the same events, order and IDs. Killing both real API processes is BLOCKED (needs the stack). |
| 1.10 | **PASS** | `01-headers-readyz.log`: `X-Instance-Id` is on 200, 404 and 503 responses across 7 routes. Also `test_health_has_instance_header`. |

## 2. Safety chain and ladder (3A)

| # | Result | Evidence |
|---|---|---|
| 2.1 | **PASS** | The `guards:` order in `config/policy.yaml` is read from config. `test_approval_guard_sees_all_results_even_if_configured_first` reorders it. |
| 2.2 | **PASS** | Each outcome reached alone: `test_guards.py` (recency, emergency, self-heal, window, idempotency, blast, autonomy, approval) |
| 2.3 | **PASS** | `test_recency_boundary_is_inclusive`, `test_recency_unknown_principal_holds_and_bots_do_not`, `test_recency_undated_change_holds`, `test_advanced_i_cause_commit_exactly_thirty_minutes_holds` |
| 2.4 | **PASS** | `test_corrected_a_is_held_at_ten_minutes`; through the API, `test_full_http_slice` |
| 2.5 | **PASS** | `test_corrected_f_is_held_for_recency_and_emergency_independently`, `test_corrected_f_is_held_with_both_reasons` |
| 2.6 | **PASS** | `test_corrected_g_recency_passes_and_self_heal_alone_refuses`, `test_approval_never_overrides_a_refusal`, `test_corrected_g_refuses_out_of_band_and_allows_the_git_pr_path` |
| 2.7 | **PASS** | `APPROVAL_MISSING`, `INVALID_TRANSITION`, `RECENT_HUMAN_CHANGE` and `VERIFICATION_REQUIRED` are each asserted (`test_commands.py`, `test_incidents_api.py`, `test_lifecycle.py`). `test_error_envelope_shape` checks the bodies. |
| 2.8 | **PASS** | `test_every_guard_is_evaluated_even_when_one_refuses` asserts one result per configured guard. |
| 2.9 | **PASS** | `test_plan_ladder.py::test_digest_is_stable_and_round_trips`, `test_edit_changes_digest_and_version_but_keeps_target`, `test_commands.py::test_plan_edit_invalidates_the_earlier_approval` |
| 2.10 | **PASS** | `test_unanswered_approval_escalates_and_is_never_auto_approved` (`approval_expired`, then ESCALATED) |
| 2.11 | **PASS** | `test_least_invasive_valid_rung_per_mechanism`, `test_config_cause_rolls_back_and_explains_each_skipped_rung`, `test_target_is_the_attributed_object_never_the_calling_service` |
| 2.12 | **PASS** | `test_worker.py::test_kill_switch_between_accept_and_effect_refuses`; chaos `test_kill_switch_mid_run` |
| 2.13 | **PASS** | `test_deny_window_holds_until_end_and_is_not_a_conflict` (until `04:00+06:00` BST), `test_variant_sync_window_holds_without_claiming_conflict` |
| 2.14 | **PASS** | `test_kill_switch_and_control_read`, `test_lifecycle_verbs_and_autonomy_routes`, `test_agent_never_approves_raises_autonomy_or_executes_l2` |

## 3. Worker, outbox and R17 (3B)

| # | Result | Evidence |
|---|---|---|
| 3.1 | **PASS (port)** / PostgreSQL **BLOCKED** | New: `test_two_workers_process_twenty_rows_exactly_once`. Two threaded workers over 20 rows; each row is done once with `attempts == 1`. The PostgreSQL `SKIP LOCKED` version is `test_outbox_claim_is_exclusive_and_expired_leases_are_reclaimed`, skipped. |
| 3.2 | **PASS (port)** | Chaos `test_worker_before_dispatch` asserts `attempts == 2` after the lease expires. `test_crash_before_effect_is_applied_once_by_the_next_claim` |
| 3.3 | **PASS (port)** | `chaos-worker_before_dispatch/manifest.json`: effects = 1 |
| 3.4 | **PASS (port)** | `chaos-worker_after_dispatch/manifest.json`: finalized by inspection, effects = 1, one `action_executed` |
| 3.5 | **PASS** (no DB configured) / stopping a real PostgreSQL **BLOCKED** | `01-headers-readyz.log`: `/readyz` 503, `/healthz` 200, incident routes 503 (fail closed). Chaos `test_db_down` |
| 3.6 | **BLOCKED** | No Traefik or PostgreSQL. `test_stack.py::test_kill_api2` first asserts both instances answer. |
| 3.7 | **BLOCKED** | **Not measured.** `scripts/kill-api.sh` measures with a 200 ms poll and writes `lb-kill-api2/manifest.json`. Its measuring logic was self-tested against a stub LB only, which is not evidence. |
| 3.8 | **PARTIAL** | `chaos-same_key_on_two_apis_one_effect` gives one effect, one outbox row and two audit rows. But the two "APIs" are two service instances in one process, which §11 calls a red flag if presented as R17. It is labelled as a limitation in the manifest. The real two-process run is BLOCKED. |
| 3.9 | **PARTIAL** | `infra/lb/dynamic.yml` has no retry middleware (inspected; stated in the file header). The live POST-to-a-dying-instance check is BLOCKED. |
| 3.10 | **PASS (port)** | `test_status_reports_worker_queue_alerts_plants_and_own_slo`: with no worker, reads work, the queue shows pending 2 and "worker heartbeat" is degraded. After the worker starts, the rows run once. |

## 4. Simulated plant and verification (3B)

| # | Result | Evidence |
|---|---|---|
| 4.1 | **PASS** | `test_calibration_reproduces_the_observed_rate_and_predicts_the_previous_config`, `test_plant_calibration_comes_from_the_stored_run` (4260/30000 reproduced), `test_unidentifiable_demand_emits_nothing` |
| 4.2 | **PASS** | `test_seeded_runs_are_identical_and_seeds_differ` |
| 4.3 | **PARTIAL** | Every plant output, verification and evidence label carries `provenance: simulated` (`test_corrected_a_executes_once_verifies_and_closes`). There is no `observations` table; plant state is in `control` rows. The UI badge is Stream 1. |
| 4.4 | **PARTIAL** | `test_exporter_serves_fixture_shaped_simulated_series` scrapes `/metrics` over real HTTP. The Prometheus query through the Collector is BLOCKED. |
| 4.5 | **PASS** | `unit/test_verification.py`, 12 tests: cause × symptom, hold, regression, low coverage → unknown, post-action windows only |
| 4.6 | **PASS** | New: `test_a_200_from_the_effect_is_not_recovery`. The adapter says `200/ok`, the plant is unchanged, `cause_removed` is false, the incident is not RESOLVED, and close is refused. |
| 4.7 | **PASS (port)** | `test_corrected_a_executes_once_verifies_and_closes`: verified (simulated), then human close, then RESOLVED |
| 4.8 | **PASS** | `test_lifecycle.py::test_closure_without_verification_is_refused`, `test_incidents_api.py` (409 `VERIFICATION_REQUIRED`) |
| 4.9 | **PASS** | `test_unknown_facts_keep_verifying_and_void_an_earlier_verification` |
| 4.10 | **PASS** | `test_corrected_h_restoring_zero_escalates_without_a_retry_loop`: route escalate (UH), ESCALATED |
| 4.11 | **PASS** | `test_m_shaped_overload_replans_as_held_load_shed_then_escalates`: held circuit break proposed, no second revert, escalates after the replans |

## 5. R11 Git saga (3B)

| # | Result | Evidence |
|---|---|---|
| 5.1 | **PASS** | A real repository under `runtime/gitops` (tests use `tmp_path/gitops`), seeded from fixture history. `test_corrected_g_…_merges_syncs_and_verifies` reads `git log`. The checklist's `infra-mesh.git` name differs: the path is `runtime/gitops`. |
| 5.2 | **PASS** | `test_revert_conflict_preserves_the_later_emergency_change` asserts only the target field changed and lists the untouched fields. |
| 5.3 | **PASS** | `test_saga_steps_are_idempotent_on_resume` and the new resume test: one `chabagan/<incident>/<digest12>` branch. |
| 5.4 | **PASS** | `test_pr_review_is_platform_only_and_resumes_the_saga` (sre gets 403; a second review gets 409). `capabilities`: `review_pr` is platform only, so the agent cannot. |
| 5.5 | **PASS** | `test_ci_rejects_a_blanket_revert_that_would_erase_the_emergency_field` |
| 5.6 | **PASS** | `03-red-flags.log`: no `--force`, `reset --hard` or blanket revert in `src`. A resumed merge reports `already` (`test_saga_steps_are_idempotent_on_resume`). Bare repositories keep no reflog by default, so the `git reflog` command itself was not used. |
| 5.7 | **PASS** | `test_corrected_g_out_of_band_refused_then_pr_path_merges_syncs_and_verifies` |
| 5.8 | **PASS** | `test_revert_conflict_preserves_the_later_emergency_change` |
| 5.9 | **PASS** | `test_sync_window_holds_the_sync_until_the_window_ends`, `test_variant_sync_window_lets_the_git_pr_proceed_and_holds_only_the_sync` |
| 5.10 | **PASS** | `test_flux_slow_out_of_band_fix_is_predicted_to_regress_and_the_pr_path_holds` |
| 5.11 | **PASS** | `test_rejected_pr_is_compensated_in_reverse_and_escalates` (`close_pr`, then `delete_branch`, as `saga_compensated`), `test_kill_switch_before_merge_compensates` |
| 5.12 | **PASS (port)** | New: `test_worker_killed_between_branch_and_pr_resumes_without_duplicates`. Worker-1 dies between `branch` and `pr_opened`; worker-2 resumes. The result is exactly one branch with steps patch, branch, pr_opened. |
| 5.13 | **BLOCKED** | The UI is Stream 1. The API returns the saga steps; the simulated parts are labelled in the receipts and in ADR 004. |

## 6. R13 self-observability (3B)

| # | Result | Evidence |
|---|---|---|
| 6.1 | **PARTIAL** | Request and worker spans with `instance.id`, `incident.id` and `outbox.kind` (`test_spans_are_recorded_for_requests`; spans in `execution.py`). Tempo search is BLOCKED. |
| 6.2 | **BLOCKED** | Metrics are emitted through the OTel meter. No Prometheus to query. |
| 6.3 | **PARTIAL** | `sanitise()` redacts secret-like keys in logs and span attributes (code). No Loki to grep, and there is no dedicated sanitiser test. |
| 6.4 | **PASS** | `/platform/status` `own_slo` is measured per instance; no traffic gives `sli: null`, not 100% (`test_status_reports_…_own_slo`). |
| 6.5 | **PASS (port)** | `test_page_burn_fires_and_clears` (fires at burn 142, clears after 2 clean evaluations; no data gives None) |
| 6.6 | **PASS (port)** | `test_dead_man_fires_when_the_worker_never_beat_and_clears_after_two_healthy_checks`, `test_stale_heartbeat_and_old_queue_fire`. Two watchdogs, one row. |
| 6.7 | **PASS (port)** | `test_controller_revert_of_an_applied_fix_fires_and_clears_the_alert` |
| 6.8 | **PARTIAL** | No exporter configured gives "degraded" with `/platform/status` still readable. A real Collector outage (`test_collector_outage`) is BLOCKED; LLM degradation is Stream 2. |
| 6.9 | **PASS (port)** | `chaos-db_down/manifest.json`: execute gives `DEGRADED_DEPENDENCY`, worker effects 0, read-only status |
| 6.10 | **BLOCKED** | The UI is Stream 1. `/platform/status` returns the alert history. |

## 7. Chaos, ADRs and C4

| # | Result | Evidence |
|---|---|---|
| 7.1 | **PARTIAL** | Passing in-process: worker before/after, DB down, kill switch mid-run, same key on two APIs (5/5). BLOCKED: kill api-2 and Collector 90 s (stack), and LLM down and agent runaway (Stream 2). |
| 7.2 | **PASS** | `artifacts/evidence/chaos-*/manifest.json`: 5 files, each with sha, UTC/BST, versions, adapters, steps, expected/observed, command, outcome, event IDs, limitations and the D23 label |
| 7.3 | **PASS** | `docs/adr/001-hexagonal-core.md`; the architecture test is the proof (0.6) |
| 7.4 | **PASS** | `docs/adr/003-event-store-outbox-idempotency.md` |
| 7.5 | **PASS** | `docs/adr/004-gitops-safe-remediation.md`: self-heal refusal, PR saga, sync windows, Flux hold, plus test links |
| 7.6 | **PARTIAL** | `docs/c4/context.md` and `container.md` match the processes in `scripts/stack-up.sh`. They can't be compared with a live `runtime/pids.json` until the stack runs. |

## 8. Integration duty

| # | Result | Evidence |
|---|---|---|
| 8.1 | **PASS** (this gate only) | `02-pytest-full.log` (238 passed, 12 skipped). Earlier gates: 3A 177 passed; 3B 235 passed. |
| 8.2 | **PASS** | `PROGRESS.md` marks nothing VERIFIED. Rows are IMPLEMENTED or BLOCKED, each with tests and the blocker. |
| 8.3 | **PARTIAL** | Contract changes are listed in `PROGRESS.md` and in the commit messages. They were not announced in a team channel first; there isn't one in this environment. |
| 8.4 | **BLOCKED** | No freeze has been declared yet. |

## 9. Acceptance roll-up

| Check | Status |
|---|---|
| A held, approve, verify, close | PASS (2.4, 4.7) |
| F held | PASS |
| G refused, then PR path | PASS |
| H escalates, no loop | PASS |
| B–E lifecycle (no page / scoped) | **BLOCKED**: detection and paging are Stream 1/2. `test_slo.py::test_corrected_sli` and `test_d7_tiers_for_c_watch_lower_tiers_only` show the burn values, but no B–E incident is driven end to end in Stream 3 tests. |
| M cause ✔, symptom ✘ | PASS |
| R17 failover measured | **BLOCKED** (3.7); 3.8 PARTIAL |
| Replay / idempotency | PASS |
| Restart persistence | PASS (port) |
| Three alerts fire and clear | PASS (port) |
| GitOps variants ×3 | PASS |
| Closure refused without verification | PASS |
| Projection rebuild checksum | PASS (port): `test_projection_rebuild_checksum_matches_and_detects_tampering`, `replay/test_rebuild.py`. `cli rebuild --verify` against PostgreSQL is BLOCKED. |

## 10. Checkpoint gates
Not filled in. The gate times (T+n) belong to the contest clock, which hasn't been set (`PROGRESS.md`: start and freeze TBD).

## 11. Red flags (`03-red-flags.log`)

| Flag | Found? |
|---|---|
| State or approvals in process memory | No module-level state in the entrypoints or application layer. **Caveat:** the 3.8 drill uses two in-process instances and is labelled as such. |
| Scenario letter or ID in a decision path | No (0.5) |
| Wall clock in a guard | No `datetime.now` or `time.time` in the domain or application layer; `test_decision_clock_is_the_replay_clock_not_the_wall_clock` |
| Plant recovery shown as `measured` | No. Plant output is `simulated`; `measured` is used only for the API's own SLO and the LB drill. |
| RESOLVED without verification and closure | No (`lifecycle.py:47`; 4.8) |
| LLM or agent changes state or approves | No (1.7, 2.14) |
| Force push, blanket revert, writes outside `runtime/gitops` | No (5.6). The repo root is `runtime_dir()/gitops`. |
| Unknown shown as zero or healthy | No (4.5, 6.4, 6.5) |
| Weakened test or edited fixture | No. Three tests were added; none was loosened. Official fixtures are untouched. |

## 12. Sign-off
Left blank: it needs an independent reviewer.
