# Stream 3B: Execution, Recovery and Platform

**Part 2 of 2 of Stream 3 (GitHub issue #3, `docs/plans/stream-3-durable-ops-platform.md`).**
**Requirements:** R6 (replay + simulated recovery), R11, R12, R13, R17, plus the chaos suite.
**Sibling:** [Part 3A: Durable Core and Safety](stream-3A-durable-core-and-safety.md), which explains why Stream 3 is split and fixes the shared contracts C1–C4. **Checks:** [Stream 3 verification checklist](stream-3-verification-checklist.md).
**Branch:** `stream-3b-execution-platform` from `main`. **Read first:** `AGENTS.md`, `plan.md` §4 (D5, D6, D15, D16, D19, D23), §5.1, §8.8, §9, §11.3, §12, §14.5; `docs/requirements/R06.md`, `R11.md`, `R12.md`, `R13.md`, `R17.md`.

---

## 1. The problem 3B solves

3A makes sure a decision is *allowed* and *recorded*. 3B makes sure the decision **actually happens once, is proven to have worked, and that the platform survives while it happens**. The statement makes each of those hard on purpose:

1. **"200 is not success, success is not recovery."** An action request can return 200 and change nothing. A config change can apply and the symptom can stay (M: retry storm keeps the service down after the revert). Only fresh post-action telemetry proves recovery (R6, R12).
2. **There is no post-action data.** Every fixture ends at 02:05 BST. Without a source of fresh windows the honest answer is "pending", forever. So we need a **simulated plant** that is labelled SIMULATED and never counted as measured (D16).
3. **The GitOps controller fights you.** In G, Argo self-heal reverts any out-of-band write with backoff 2, 6, 18, 54, 162, 300 s, giving a flap of ~0.7% ↔ 14%. The only safe fix is to change the *desired state* in Git through a reviewed PR (R11). The PR must not erase a later emergency change (`CHG-2207`), must respect deny sync windows, and must outlast Flux's 10-minute reconcile.
4. **Processes die.** The worker can crash *after* the external effect and *before* recording it. An API can die mid-incident. The Collector, the LLM or the DB can go away. R17 demands two API processes behind an **active** health-checking LB, a separate worker, and no loss and no duplicates.
5. **The platform must watch itself.** R13 requires spans for every stage, tool, LLM call and saga step, an own SLO, and **three alerts that really fire and clear**, including a dead-man that works when the worker is dead.

## 2. The solution in one paragraph

A separate **worker** process claims outbox rows (`FOR UPDATE SKIP LOCKED` + lease). Before any effect it re-reads the kill switch, re-runs 3A's guard chain and **inspects** the target by idempotency key, so it never blind-repeats. It executes through the `Remediation` port: either the **simulated plant** (a seeded, deterministic model of the mesh pool plus GitOps controllers that emits fixture-shaped telemetry) or the **Git PR saga** (a real local bare repo with branch, field-level patch, PR record, human approval, CI, merge and simulated sync, with compensations in reverse). **Verification** keeps `cause_removed`, `symptom_resolved` and `hold` as three independent facts computed only from post-action windows. Two API processes sit behind **Traefik** with an active `/readyz` check. Everything emits OTel to the real Collector, and three alerts persist fire/clear rows.

---

## 3. What 3B owns (files)

| Area | Paths |
|---|---|
| Worker entry point | `backend/src/ops/entrypoints/worker.py` |
| Application | `application/saga.py`, `application/stages.py` (orchestration shell; stage bodies belong to S1/S2) |
| Domain | `domain/verification.py` |
| Remediation adapters | `adapters/remediation/plant/` (model, controller, exporter, emitter), `adapters/remediation/gitpr/` |
| Notification | `adapters/notify/` (local inbox table, idempotent publish) |
| Self-observability | `adapters/otel/` (SDK setup, span helpers, metrics), alert evaluators |
| Infra and scripts | `infra/lb/traefik.yml`, `infra/lb/dynamic.yml` (exist), `infra/compose.override.yml`, `infra/BINARIES.md`, `scripts/stack-up.*`, `stack-down.*`, `kill-api.*`, `collector-outage.*` |
| Runtime (gitignored) | `runtime/gitops/infra-mesh.git`, `runtime/gitops/work/`, `runtime/plant-flags.json`, `runtime/logs/`, `runtime/pids.json` |
| Tests | `backend/tests/chaos/`, `tests/integration/test_worker.py`, `test_saga.py`, `test_plant.py`, `tests/unit/test_verification.py` |
| Docs | `docs/adr/004-gitops-safe-remediation.md`, `docs/c4/context.md`, `docs/c4/container.md` |

**3B never** writes `events` directly. Every state change goes through 3A's `AuditStore.append` / `IncidentCommand.dispatch` (contracts C1 and C4). 3B doesn't edit migrations; it asks 3A for a `00N_*.sql` if it needs a table (e.g. `saga_steps`, `pr_records`).

**Scripts on Linux:** `plan.md` §14.5 specifies `.ps1` (Windows Path B). This host is Linux, so ship `scripts/*.sh` twins (same names, same behaviour: PIDs to `runtime/pids.json`, logs to `runtime/logs/<name>.log`), or use Path A (Docker + HAProxy `inter 2s fall 2 rise 2`). Record the choice in `PROGRESS.md` and `infra/BINARIES.md`.

---

## 4. Contracts 3B consumes and provides

| From | What | Used for |
|---|---|---|
| 3A (C1) | `AuditStore.append` | every receipt, saga step, verification, alert event |
| 3A (C2) | outbox kinds `execute_action`, `saga_step`, `notify`, `run_agent` | work to claim |
| 3A (C3) | `GuardChain.evaluate` + `combine` | re-check immediately before the effect |
| 3A (C4) | commands `RecordReceipt`, `RecordVerification`, `EscalateIncident`, `RecordSagaStep` | report results |
| 3A | `control` (kill switch, autonomy, X2 flags), `heartbeats` | gate effects, dead-man |
| S1 | R8 evaluator (`domain/slo.py`, counters) | `symptom_resolved` on post-action windows |
| S2 | Collector config + `prometheus` receiver | scrape the plant exporter `127.0.0.1:9464/metrics` |

3B **provides**: the plant exporter on `:9464/metrics` (for S2's Collector), `/platform/status` content (breakers, heartbeats, queue, alerts, plant parameters, degraded labels) and the LB origin `http://127.0.0.1:8080` the UI uses.

---

## 5. Worker (R5 execution half, R17)

### 5.1 Claim loop

```sql
UPDATE outbox SET status='leased', lease_owner=$worker, lease_until=now()+interval '30 seconds',
                  attempts=attempts+1
WHERE id = (
  SELECT id FROM outbox
  WHERE (status='pending' AND available_at <= now())
     OR (status='leased'  AND lease_until  <  now())        -- reclaim a dead worker's lease
  ORDER BY id
  FOR UPDATE SKIP LOCKED
  LIMIT 1)
RETURNING *;
```
The claim **commits before** dispatch, so the external call runs outside any DB transaction. A long step renews its lease. The heartbeat is written to `heartbeats(component='worker')` every 5 s.

### 5.2 Executing an `execute_action` row: never blind-repeat

```mermaid
flowchart TD
  C[claim row] --> K{kill switch on?}
  K -- yes --> ESC[RecordReceipt refused + EscalateIncident]
  K -- no --> I{Remediation.inspect key}
  I -- receipt exists --> FIN[finalize: RecordReceipt from inspected state]
  I -- unknown / ambiguous --> HOLD[EscalateIncident 'uncertain state' — never re-apply]
  I -- not applied --> G{GuardChain re-check + approval digest + current target value == expected}
  G -- not PASS --> REF[action_refused with guard reason, mark done]
  G -- PASS --> A[Remediation.apply cmd, key]
  A --> R[RecordReceipt → EXECUTING→VERIFYING]
  R --> D[outbox done]
```

- **Crash before apply:** the lease expires, another claim happens, `inspect` says "not applied", and the action runs once.
- **Crash after apply, before record:** the lease expires, `inspect` finds the receipt (plant: applied-key ledger; Git: deterministic branch `chabagan/<incident>/<action-hash>` exists), so it **finalizes** without a second effect.
- **Stale precondition** (live value ≠ `expected_current`): REFUSE with `stale_precondition`, then replan. Never overwrite.
- **Retries:** only transient adapter errors, within the retry budget, with backoff. **No retry** on permanent errors or on ambiguous non-idempotent effects (`adapters/_resilience.py`).

### 5.3 Two APIs + LB (R17)

- `infra/lb/dynamic.yml` (exists) gives Traefik an active `healthCheck {path: /readyz, interval: 2s, timeout: 1s}` over `127.0.0.1:8001` and `:8002`, with **no retry middleware**, because a POST must not be replayed blindly.
- `/healthz` = process alive. `/readyz` = DB reachable + migrations applied (exists). LLM or telemetry loss does **not** fail readiness; it shows as a labelled degraded state on `/platform/status`.
- No sticky sessions and no in-memory state. Both APIs share PostgreSQL.
- The LB forwards `X-Request-Id` and `Idempotency-Key`.
- **Drill:** run `kill-api 2` at time t0 and poll `GET /readyz` through the LB every 200 ms, logging `X-Instance-Id`. The removal time is the first instant after which only `api-1` answers. Record the **measured** value. `plan.md` expects about 4 s, but report what you see, not the expectation. The UI and history keep working throughout.

---

## 6. Simulated plant (R6 post-action data, D16)

**Purpose:** honest fresh telemetry after an action, since fixtures stop at 02:05. Everything it emits carries `provenance=simulated`, the UI shows a SIMULATED badge, and it is never counted as measured.

**State:** live object values `(kind, name, field)`; Git desired state (read from the bare repo); out-of-band overrides; a controller model per path from **fixture context** (Argo `self_heal` + `self_heal_backoff_seconds`, Flux `interval`, sync windows); offered load from the stored request rate (optionally the 72 h diurnal shape).

**Per replay-clock tick (default 1 simulated minute):**
1. `capacity` from the effective pool fields (`maxConnections`, `http1MaxPendingRequests`, `http2MaxRequests`).
2. `reject_fraction = max(0, 1 − capacity / demand)`. `demand` is **calibrated from stored data**: the pre-change config must reproduce the observed baseline error rate and the current config the observed incident rate. It never comes from scenario labels. An invalid value such as `0` means upstream unavailable: `UH`, 100% (H).
3. **Retry feedback:** `effective_load = demand × (1 + p + p²)` for 2 retries. If the load stays above capacity after the cause is removed (detected from post-revert counters), `p` stays high. That reproduces M's metastable state from data, not from a flag.
4. **Controller:** Argo reverts an out-of-band override after the next backoff step (this raises `controller_reverted_action`). Flux reconciles every `interval`. A deny window defers reconciliation.
5. **Emit** the next window of request rows, counters and a few logs/spans in the **fixture schemas** through the same ingestion ports. In live mode also expose `127.0.0.1:9464/metrics` (scraped by S2's Collector `prometheus` receiver) and send spans/logs over OTLP.

**Rules:** seeded and deterministic; parameters visible on `/platform/status`; labelled "model" in ADR-002 (S1) and ADR-004; verification uses post-action windows only.

**Reference idea X3 (OTel Demo `flagd`):** `runtime/plant-flags.json`, e.g. `{"payout_failure": 0 | 0.1 | 0.5 | 1}`, gives repeatable drills that a judge can trigger live. It drives the plant only, and never fixtures or decision logic.

---

## 7. Verification (R12, `domain/verification.py`, pure)

Three independent facts, each `true | false | unknown`, with evidence and time:

| Fact | True when | Source |
|---|---|---|
| `cause_removed` | Git desired value **and** plant live value both equal the target, and sync is confirmed. For a non-mesh cause (L), the named dependency is healthy. | Git HEAD, plant state, sync event |
| `symptom_resolved` | S1's R8 evaluator on **post-action windows only** shows the relevant SLIs (availability, latency, merchant/route) back at target with enough coverage | plant-emitted windows |
| `hold` | both stay true for `hold_minutes ≥ controller interval + margin` (Argo: max backoff + 2 min; Flux: 10 + 2 min). Accelerated on the replay clock and labelled. | replay clock |

Outcomes:
- **all true** → `recovery_verified` (labelled SIMULATED), waiting for a human closure (3A's closure command checks it).
- **regression during hold** (e.g. a controller revert) → `verification_failed` + alert `controller_reverted_action`.
- **cause ✔ symptom ✘ (M)** → propose a **held** load-shed / circuit-break step (needs approval). No second revert; escalate after `verification.max_replans` (2).
- **H** (prior value `0` is also broken) → verification fails → `incident_escalated` with the evidence bundle, **no retry loop**; history and `/platform/status` stay readable.
- **No post-action data** → `unknown` → status stays VERIFYING (pending), never RESOLVED.
- **New data after verification but before closure** invalidates the verification, and closure is refused again.

---

## 8. Git-native remediation saga (R11, D15)

**Repo:** a real local bare repo `runtime/gitops/infra-mesh.git`, seeded from the fixture change history so HEAD holds the bad value, with a working clone in `runtime/gitops/work/`, driven by the `git` CLI. PR record, CI runner and controller are **simulated and labelled**. It never touches the organizer repo or any remote.

| # | Step | Success receipt | Compensation (reverse order) |
|---|---|---|---|
| 1 | Field-level patch against HEAD: parse YAML, change **only** the target field, verify the expected current value | dry-run diff + list of untouched fields | none |
| 2 | Branch `chabagan/<incident>/<action-hash>` + commit | branch SHA | delete our branch |
| 3 | PR record (DB) + evidence bundle | PR id | close PR |
| 4 | Human approval of the exact diff digest (platform role; L1/L2) | approval event | close PR; timeout → escalate |
| 5 | CI: path allowlist, only the intended field changed, later emergency fields preserved (`CHG-2207`), YAML parses, policy tests | CI pass receipt | close PR, delete branch |
| 6 | Merge to `main` (fast-forward or merge commit; **never force-push**) | merge SHA | a **new** revert PR that needs approval; history and emergency commits are never erased |
| 7 | Await controller sync (plant model; deny window → HOLD; Flux interval) | live = desired | escalate on timeout |
| 8 | Verify (§7) | cause ✔ / symptom per §7 | → PLANNING or ESCALATED |

**Rules:** each step is idempotent and resumable (`inspect` the branch, PR row and merge SHA after a restart). No auto-merge. The model is never an approver. A plain `git revert` is rejected. On failure, completed steps are compensated **in reverse** and every compensation is an event (`saga_compensated`).

**Variant behaviour:**
- `gitops-revert-conflict`: the patch preserves the later emergency field `CHG-2207`; a blanket revert would erase it, so CI rejects that.
- `gitops-sync-window`: the deny window is active (BST), so sync is held and re-checked at window end. Never claim an "active conflict".
- `gitops-flux-slow`: the hold covers > 10 min, and an out-of-band "fix" is predicted to regress at T+10 min.
- **G:** the self-heal guard refuses the out-of-band action (3A), and this saga is the offered L1 path.

---

## 9. Self-observability (R13)

- **Spans** (OTel SDK in API and worker): one per stage, tool call, LLM call, action and saga step, with `incident.id`, `run.id`, `instance.id`. Exported to the real Collector, queried back from Tempo.
- **Metrics:** request count/duration/errors, outbox depth, oldest-pending age, heartbeat age, actions ok/fail/replayed, LLM latency/tokens, breaker state, query count.
- **Logs:** structured and sanitised (no keys, no prompts with secrets, no customer data).
- **Own SLO:** 99.9% of API requests not 5xx over 1 h, from our own metrics. Report only the measured value. Reference idea **X10:** use the Collector `spanmetrics` connector if contrib 0.111.0 has it; otherwise keep SDK metrics.
- **Degraded mode:** the Collector, a backend or the LLM down → a labelled degraded state; `/platform/status` stays readable. **DB down → actions fail closed** (no effect without an audit row) and the UI shows read-only.

**Three alerts** (persisted in `alerts`, events `alert_fired` / `alert_cleared`, published through `adapters/notify` idempotently):

| Alert | Condition | Clears when | Evaluated by |
|---|---|---|---|
| `slo_page_burn` | any tier FIRING (or a provisional page, D7) on an edge service | no tier firing for 2 consecutive evaluations | worker |
| `worker_stall` | heartbeat age > 30 s **or** oldest pending outbox > 60 s | heartbeat < 10 s and queue age < 30 s for 2 checks | **API watchdog** (dead-man, D19: works when the worker is dead) |
| `controller_reverted_action` | live value ≠ the value our action applied, with a controller sync event after it | desired state aligned (PR merged) or incident resolved | worker |

The alert ladder matches Sloth's page/ticket split (5m/1h ×14.4, 30m/6h ×6, 2h/1d ×3, 6h/3d ×1), which independently confirms the tiers S1 computes.

---

## 10. Workflow: corrected A, end to end on the 3B side

```mermaid
sequenceDiagram
  participant OB as outbox
  participant W as worker
  participant G as GuardChain (3A)
  participant P as plant
  participant V as verification
  participant CMD as IncidentCommand (3A)
  OB->>W: claim execute_action (lease 30 s)
  W->>W: kill switch off?
  W->>P: inspect(key) → not applied
  W->>G: re-check (recency approved, digest matches, target value = 20/10)
  W->>P: apply(maxConnections 20→200, pending 10→1024, key)
  P-->>W: receipt {applied_at, before, after}
  W->>CMD: RecordReceipt → EXECUTING→VERIFYING
  loop each replay tick
    P->>P: tick → emit post-action windows (SIMULATED)
    W->>V: evaluate(cause, symptom, hold)
  end
  V-->>W: all true after hold
  W->>CMD: RecordVerification → recovery_verified
  Note over CMD: human closure via 3A (sre, rationale, budget)
```

For **G** the worker never gets an `execute_action` for the out-of-band path, because 3A refused it. It gets `saga_step` rows for the PR path instead. For **H** verification fails and the worker dispatches `EscalateIncident`.

---

## 11. Tasks, in order (with done criteria)

| # | Window | Task | Done when |
|---|---|---|---|
| B1 | T0→T+2 | Agree contracts C1–C4 with 3A. Start the native stack (or Docker), write `infra/BINARIES.md`, `scripts/stack-up/down` | the smoke checklist (`plan.md` §14.5) runs |
| B2 | T0→T+6 | Plant model + controller + emitter (no DB needed: unit-testable against stored fixture rows); exporter `:9464/metrics` | calibration reproduces baseline and incident rates; seeded runs identical; H's `0` → UH 100% |
| B3 | T+2→T+6 | `verification.py` (pure) | each cause × symptom combination; hold not met; regression; no-data → unknown; HTTP 200 ≠ success |
| B4 | T+4→T+8 | `worker.py`: claim/lease/reclaim, inspect-before-apply, guard re-check, receipts, heartbeat | kill worker before/after dispatch → no loss, no duplicate |
| B5 | T+4→T+8 | Two APIs + Traefik; `kill-api` script; measure removal | measured time recorded; UI works; same key on both APIs → one effect |
| B6 | T+6→T+10 | Wire A: approve → plant → verify | A reaches VERIFYING → verified (SIMULATED); H escalates; M held load-shed, no loop |
| B7 | T+8→T+12 | `gitpr` adapter + `saga.py` (steps, compensations, resume) | G's PR path; `CHG-2207` preserved; sync-window HOLD; flux-slow hold > 10 min |
| B8 | T+10→T+14 | OTel spans/metrics/logs; three alerts + dead-man; `/platform/status`; notify inbox | each alert fires **and** clears, history visible |
| B9 | T+14→T+20 | Chaos suite (§12), ADR-004, C4 context + container | chaos green; C4 matches the running processes |

## 12. Chaos suite (`backend/tests/chaos`, stack up)

| Test | Inject | Expect |
|---|---|---|
| `test_kill_api2` | kill api-2 mid-incident | LB removes it within the measured interval; UI/history work; replay via api-1 → one effect, two audit rows |
| `test_worker_before_dispatch` | kill the worker after claim, before apply | lease expires; another claim applies once |
| `test_worker_after_dispatch` | kill the worker after apply, before record | `inspect` finds the receipt and finalizes; no second effect |
| `test_collector_outage` | stop the Collector 90 s | degraded label; no duplicate data after resume |
| `test_llm_down` | block the LLM endpoint | breaker opens → rules fallback, labelled "not an AI demo"; other adapters unaffected |
| `test_db_down` | stop PostgreSQL | actions fail closed; readiness 503; status shows read-only |
| `test_kill_switch_mid_run` | turn the kill switch on during a running agent/action | no effect after the switch; refusal recorded |
| `test_agent_runaway` (X2) | `control.agent_runaway=true` | the budget guard stops the loop; escalate with trajectory |

Each run writes `artifacts/evidence/<run-id>/manifest.json` (UTC + BST, code SHA, fixture SHA256/seed, versions, adapters, steps, expected, observed, command, exit code, event/trace IDs, limitations, D23 label).

---

## 13. Ideas borrowed from the reference repos (`docs/reference-ideas.md`)

| Idea | From | Where in 3B |
|---|---|---|
| Fault flags with percentage variants (X3) | OTel Demo `flagd` | `runtime/plant-flags.json` drives repeatable plant drills |
| Agent fault flags shown on Platform health (X2) | OTel Demo `aiRunawayAgent`, `aiSlowResponse` | chaos tests + Platform health toggles |
| `spanmetrics` for own RED metrics (X10) | OTel Demo collector | own-SLO panel without hand-written counters |
| Page/ticket alert ladder | Sloth | `slo_page_burn` naming and tiers |
| Change tracking as context | Robusta | `controller_reverted_action` evidence = sync events on the timeline |
| Don't treat a PR as recovery | HolmesGPT opens PRs but has no approval gate | our PR is step 3 of 8; recovery only after verify + human close |

**Rejected:** a real Kubernetes/Argo/Flux cluster, Forgejo/Gitea, Alertmanager and the full OTel Demo deployment. Each is too heavy for 24 h, and the brief allows labelled synthetic stand-ins.

## 14. Risks and mitigations (3B)

| Risk | Mitigation |
|---|---|
| Native Tempo/Traefik misbehave on this host | test in hour 1; fall back to Path A (Docker + HAProxy) |
| The plant looks like faked recovery | SIMULATED badge, provenance column, calibration from stored data, ADR-004 says "model" |
| Double effect after a crash | inspect-before-apply with deterministic keys/branches; chaos tests prove it |
| Alert flapping during a deliberate pause | 2-check recovery rule; document the pause in the evidence |
| Saga leaves a half state | reverse compensations as events; resume by inspection |

## 15. Hand-off report (per `AGENTS.md`)

For each task: requirement IDs, changed paths, commands + exit status, evidence path, measured numbers (LB removal time, alert fire/clear timestamps), known gaps, next dependency.
