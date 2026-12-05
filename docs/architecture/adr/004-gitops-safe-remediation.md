# ADR 004: GitOps-safe remediation, worker execution and verification

- **Status:** Accepted. Original in-process verification and host blockers below are historical; use the maintained testing guide for current database/stack gates, not this document as a live environment report.
- **Requirements:**
  - R4: an action takes effect once.
  - R11: GitOps-safe remediation.
  - R12: verification and replan.
  - R13: self-observability and alerts.
  - R17: recovery.
  - D16: simulated targets are labelled.

## Context
- An approved remediation is only a decision recorded as an `outbox` row. Something must apply it exactly once and survive a crash on either side of the effect.
- The applied change must not be silently reverted by a GitOps controller (Argo CD self-heal, Flux reconcile).
- Recovery must be judged on post-action evidence, not on an HTTP 200.
- No real cluster is available, and AGENTS.md forbids raw cluster writes. The remediation target is therefore a **model**: a seeded, deterministic simulated plant. Everything it produces carries `provenance: "simulated"`.

## Decision

### Worker: the outbox is the only path to an effect
`application/execution.py` holds `Executor`; `entrypoints/worker.py` holds the loop.

1. **Claim.**
   - `claim_outbox(owner, now, lease)` uses `FOR UPDATE SKIP LOCKED` and commits before any effect.
   - A lease that expires without being finished is reclaimed by any worker, and `attempts` increments.
2. **Inspect before apply.**
   - The plant and the git adapter are asked, by idempotency key, whether the effect already happened.
   - If it did (the previous worker crashed after the effect), the receipt is recorded by inspection and nothing is re-applied.
3. **Re-check before the effect.**
   - The kill switch and the full guard chain run again through `CommandService.recheck`; the action's own idempotency key is excluded from the guard.
   - If any guard fails, a refusal is recorded and the incident escalates.
4. **Dry-run, then apply, then record** through the 3A command `record_execution`.
   - `applied` queues a `verify_action` row.
   - A transient failure is retried with backoff up to `max_attempts`. After that the row goes `dead` and the execution is recorded `uncertain`, never `applied`.
5. **Heartbeat.**
   - The worker beats every 5 s.
   - Each API runs a dead-man watchdog. It fires `worker_stall` when the beat is older than 30 s or the oldest pending row is older than 60 s, and clears it after 2 healthy checks.

### Simulated plant (D16, `adapters/remediation/plant`)
- **Capacity:** `maxConnections + http1MaxPendingRequests` (Envoy's default pending limit is 1024). `maxConnections ≤ 0` means every request is refused (UH 100%).
- **Calibration:** demand comes from the run's stored counters (`run_stats`) or from `observed_config` plus stats. If neither exists, verification is `pending`, not `verified`.
- **Retry feedback:** load = demand × Σ pⁱ. This is why removing the cause can still leave an overload (scenario M).
- **Controllers:**
  - Argo self-heal reverts drift with backoff.
  - Flux reconciles on its interval.
  - A deny sync window holds the sync and logs one `sync-skipped` per window.
- **Labelling:**
  - State lives in `control` rows `plant:<incident>` and `plant:ledger`.
  - Parameters are visible on `/platform/status`; a Prometheus exporter runs on `:9464`.
  - Every value is labelled `simulated`.

### Git PR saga (R11, `application/saga.py`, `adapters/remediation/gitpr`)
This runs against a **real local bare repository** through the `git` CLI, with a sanitised environment and no force push. The steps:

1. `patch`
   - A field-level YAML edit of only the intended field.
   - Later, unrelated changes are preserved, so there is no blanket revert (CHG-2207).
2. `branch`
   - The branch name is deterministic: `chabagan/<incident>/<digest12>`. A resume finds it instead of duplicating it.
3. `pr_opened`
   - The PR record is a `saga_step` event.
4. `review`
   - Platform role only (`POST /incidents/{id}/actions/{action_id}/pr-review`), against the exact diff digest.
   - A stale digest is refused with 409 `PLAN_SUPERSEDED`. A PR can be reviewed only once.
5. `ci`
   - Simulated CI checks the path allowlist, that the YAML parses, and that only intended fields changed.
6. `merge`
   - `--no-ff`. A resumed merge is reported as `already` and is not repeated.
7. `sync`
   - The simulated controller sync.
   - A deny window gives `held` and then `ok`. The sync-window guard therefore passes the git channel and holds the sync.
8. `applied`
   - The receipt carries `preserved_values`.

**Failure path:**
- A CI failure or a rejected review compensates in reverse: `close_pr`, then `delete_branch`. The execution is recorded `failed`.
- A review timeout escalates.
- A sync timeout is recorded `uncertain`.
- The kill switch is re-checked before the merge.

### Verification (R12, `domain/verification.py`, pure)
- **Facts:** three tri-state facts plus a hold. Each fact is true, false or unknown.
  - `cause_removed`
  - `symptom_resolved` (≥ `min_requests`; no data is unknown)
  - `hold` over `required_hold` = the longest controller horizon + 2 min (default 5 min)
- **Verdict:** `verified` only when all three are true over the hold, and only from post-action windows.
- **Failure route:**
  - Cause removed but symptom persists with `UO` → `replan_load_shed`. The next plan becomes a circuit break; it still needs approval.
  - With `UH` → `escalate`.
  - Otherwise → `replan`.
  - `max_replans` bounds the loop. After it, the incident escalates.

### Self-observability (R13)
- **Telemetry:** OpenTelemetry SDK spans and metrics, exported over OTLP/HTTP when `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
- **Degraded mode:** spans otherwise stay in memory and `/platform/status` says so. A Collector outage is probed (`:13133`) and labelled. It never fails readiness or blocks an action.
- **Alerts:** `slo_page_burn` (5-window burn ≥ 14.4), `worker_stall` and `controller_reverted_action`.
  - The partial unique index `alerts_one_firing` allows only one firing row per name, even with two evaluators.
  - Notifications are idempotent by key.

## Consequences
- **Gained:**
  - A crash before or after the effect yields exactly one effect.
  - Two APIs that receive the same key produce one outbox row.
  - A controller can't silently undo a fix: `controller_reverted_action` fires.
- **Simulated, not measured:**
  - Recovery numbers from the plant demonstrate the decision logic, not a production cluster. The UI must show the SIMULATED badge.
- **Contract changes, announced in `PROGRESS.md`:**
  - New ports.
  - Migration `003_stream3b_worker.sql`.
  - Event `pr_reviewed`.
  - Capabilities `record_saga_step` and `review_pr`.
  - Outbox kinds `verify_action` and `saga_step`.
  - The `record_verification` route field.
  - The git sync-window guard change.

## Verification
- **Passing (in-process store port; real git):**
  - `tests/unit/test_verification.py`
  - `tests/integration/test_worker.py`, `test_saga.py`, `test_plant.py`, `test_alerts.py`
  - `tests/api/test_platform_api.py`
  - `tests/chaos/test_drills.py`, with evidence in `artifacts/evidence/chaos-*/manifest.json`
- **BLOCKED:**
  - `tests/integration/test_postgres_store.py` needs `DATABASE_URL`.
  - `tests/chaos/test_stack.py` needs `CHAOS_STACK=1` and the stack from `scripts/stack-up.sh`; see `infra/BINARIES.md`.
  - `test_llm_down` and `test_agent_runaway` exercise the reasoning adapter path.
