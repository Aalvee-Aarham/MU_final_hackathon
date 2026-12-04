# Stream 3A: Durable Core and Safety Chain

**Part 1 of 2 of Stream 3 (GitHub issue #3, `docs/plans/stream-3-durable-ops-platform.md`).**
**Requirements:** R2 (confirm/correct/decline), R4, R5, R6 (closure command), plus the integrator duty.
**Sibling:** [Part 3B: Execution, Recovery and Platform](stream-3B-execution-recovery-platform.md). **Checks:** [Stream 3 verification checklist](stream-3-verification-checklist.md).
**Branch:** `stream-3a-durable-core` from `main`. **Read first:** `AGENTS.md`, `plan.md` §4 (D6, D9, D13, D14, D21, D22, D24), §6, §7, §8.6, §8.7; `docs/requirements/R04.md`, `R05.md`, `R06.md`; `docs/03-DATA-API-CONTRACTS.md`.

---

## 1. Why Stream 3 is split

Issue #3 gives one person eight task groups, 17 owned paths, three process types and the integrator role. That is the critical path of the whole build: Streams 1 and 2 can't show a closed incident until the store, the commands, the worker and the plant all exist. One person working through it in order (store → guards → worker → plant → saga → R13 → chaos) finishes the plant at about T+10, so the corrected-A vertical slice the team needs by T+4 slips.

The split cuts along the one seam the architecture already has: **deciding** vs **doing**.

| | 3A: Durable Core and Safety (this file) | 3B: Execution, Recovery and Platform |
|---|---|---|
| Question it answers | "Is this decision allowed, and is it recorded forever?" | "Did the effect happen exactly once, did it work, and is the platform still up?" |
| Runs in | the API processes (and pure domain code) | the worker process, the plant, the LB, the Collector side |
| Requirements | R2 confirm, R4, R5, R6 closure | R6 replay/plant, R11, R12, R13, R17 |
| Writes to the DB | events, outbox rows, idempotency rows, projections, control | outbox status/leases/receipts, heartbeats, alerts, saga receipts (always through 3A's `AuditStore`) |

The two halves meet at four contracts, fixed in §6 below **before** either side writes code. After that they can build in parallel.

---

## 2. The problem 3A solves

The product is an incident commander that may change a payment platform's mesh config. The statement and the scenarios make that dangerous in specific ways:

1. **Duplicate effects.** An operator double-clicks "Execute", or the LB sends the same POST to api-1 and api-2. Without a durable key the plant gets two rollbacks (R5, R17).
2. **Lost history.** If state lives in a mutable `incidents` row or in process memory, an API restart or a correction erases what happened and who decided it (R5, §19 Event Sourcing).
3. **Unsafe actions that look reasonable.** The "obvious" rollback is wrong in several scenarios:
   - **A:** the bad commit `a41f9c2` is a human change only **10:00** old at decision time, so it must be held for approval.
   - **F:** the change is **22:00** old *and* carries `EMERGENCY-1142` (a deliberate mitigation), so it is held for two independent reasons.
   - **G:** the change is **34:00** old, so recency **passes**, but Argo self-heal owns `infra/mesh`. An out-of-band write would fight the controller, so it must be **refused** (not held) and the Git PR path offered.
   - **I (advanced):** the cause commit is **exactly 30:00** old, which is why the recency guard is inclusive (D9).
4. **Approval that doesn't mean what it says.** A plan approved, then edited, then executed. An approval by the wrong role. The model "approving" itself.
5. **Closure without proof.** A request returning 200 is not success, and success is not recovery. RESOLVED needs a verification record **and** a human closure (R6, §9).
6. **Errors that hide the reason.** Judges probe with bad inputs. Each refusal must say which rule fired, and the codes must stay distinct: `APPROVAL_MISSING` ≠ `INVALID_TRANSITION` ≠ `RECENT_HUMAN_CHANGE` ≠ `VERIFICATION_REQUIRED`.

## 3. The solution in one paragraph

Every mutation enters through one driving port, `IncidentCommand.dispatch(command, actor)`. It runs the statement-§12 validation order: fields → IDs → **idempotency** → role/approval → state. The domain then decides with pure code: the lifecycle table, the guard chain from `config/policy.yaml` and the plan digest. The result is appended to the `events` stream **together with** its outbox row and projection update in **one PostgreSQL transaction** (D13). Nothing executes in the API. The API only records an *intent* (an outbox row). 3B's worker picks it up, re-checks the guards and does the effect. Every refusal is an event too. Projections can be rebuilt from events and compared by checksum.

---

## 4. What 3A owns (files)

Contracts are shared: announce any change in the team channel **before** editing (`AGENTS.md`).

| Area | Paths | Status today |
|---|---|---|
| Shared contracts | `backend/src/ops/domain/ports.py`, `events.py`, `errors.py`, `lifecycle.py` | exist (base app); extend, don't break |
| Migrations | `backend/migrations/` (`001_init.sql` exists; add `002_*.sql` only, never edit an applied one) | exists |
| Domain | `domain/guards.py`, `domain/ladder.py`, `domain/plan.py`, `domain/capabilities.py` | new |
| Application | `application/commands.py`, `queries.py`, `projections.py`, `bus.py` | new |
| Store adapter | `adapters/store/postgres.py`, `adapters/store/sql/*.sql` | new |
| Clock adapter | `adapters/clock/` (`wall.py`, `replay.py`) | new |
| Entry points | `entrypoints/api.py` (exists), `entrypoints/cli.py`, `entrypoints/bootstrap.py` (composition root) | partial |
| Config | `config/policy.yaml` (exists), `config/adapters.yaml` (exists) | exist |
| Docs | `docs/adr/001-hexagonal-core.md`, `docs/adr/003-event-store-outbox-idempotency.md`, `PROGRESS.md` | new / exists |

**3A does not touch:** `entrypoints/worker.py`, `application/saga.py`, `domain/verification.py`, `adapters/remediation/*`, `adapters/notify/`, `adapters/otel/`, `infra/lb/`, `scripts/*` (all 3B), or anything in Streams 1 and 2.

---

## 5. Domain model 3A implements

### 5.1 Lifecycle (already in `domain/lifecycle.py`; 3A wires it to commands)

```mermaid
stateDiagram-v2
  [*] --> DETECTED
  DETECTED --> ATTRIBUTING
  ATTRIBUTING --> ATTRIBUTED: candidate + evidence + ≥1 ruled-out
  ATTRIBUTING --> NEEDS_REVIEW: declined / ambiguous
  NEEDS_REVIEW --> ATTRIBUTING: reviewer input
  ATTRIBUTED --> PLANNING
  PLANNING --> AWAITING_APPROVAL: an action needs approval
  PLANNING --> EXECUTING: all L3 + all guards PASS
  PLANNING --> ESCALATED: refusal / budget
  AWAITING_APPROVAL --> EXECUTING: approval of exact digest
  AWAITING_APPROVAL --> NEEDS_REVIEW: rejected
  AWAITING_APPROVAL --> ESCALATED: timeout (10 min)
  EXECUTING --> VERIFYING: effect completed (≠ request 200)
  EXECUTING --> ESCALATED: effect failed / kill switch / uncertain
  VERIFYING --> RESOLVED: verification record + human closure
  VERIFYING --> PLANNING: not recovered, within retry budget
  VERIFYING --> ESCALATED: failed / budget spent
  ESCALATED --> PLANNING: human resumes
  RESOLVED --> ATTRIBUTING: reopen (closure kept)
```

Rules:
- `check()` raises `INVALID_TRANSITION` naming the current status and the allowed next states.
- `RESOLVED` additionally needs `has_verification and has_closure`, else `VERIFICATION_REQUIRED`.
- Processing state (`stage`, `stage_status`) and decision state (`human_decisions[]`) are separate projection fields.
- A recurrence after closure is a **new** incident with `recurrence_linked` to the old one.

### 5.2 Recovery ladder (`domain/ladder.py`, R4)

Order: `retry_with_backoff → refresh → circuit_break → fall_back → roll_back → quarantine → escalate`, plus `open_revert_pr` (L1, the R11 path). Each rung's idempotency class, reversibility and autonomy level come from `config/policy.yaml` (`ladder:`), never from code constants.

The planner:
1. takes the mechanism from the confirmed attribution (from Stream 2's proposal, confirmed through 3A's command);
2. walks the ladder from the bottom and picks the **least invasive rung valid for that mechanism**;
3. records *why each lower rung was skipped* (for example "retry_with_backoff skipped: UO overflow is capacity-bound, retries amplify load ×1.08");
4. never proposes "restart the service that looks broken" first, and never restarts a healthy caller (`payments-api` is the caller in A, not the broken service);
5. marks an action **not auto-executable** if reversibility is unknown or evidence is missing.

Each `Action` (frozen dataclass):

```text
action_id, rung, target{kind,name,path,field}, expected_current{value,version},
desired_value, idempotency_class (idempotent|non_idempotent|irreversible),
reversible, undo{field,value}, blast_scope{routes,services}, required_autonomy (L0–L3),
evidence_refs[], dry_run (filled by 3B's Remediation.dry_run), guard_results[]
```

### 5.3 Plan digest (`domain/plan.py`)

`digest = sha256(canonical_json(ordered actions minus guard_results/dry_run timestamps))`, with sorted keys, UTF-8 and no whitespace. Rules:
- An approval binds `(plan_id, digest, action_id?, args)`.
- **Any edit creates a new plan version with a new digest.** The old approval is not deleted; it becomes `superseded` (event `plan_edited`), and executing against it returns `APPROVAL_MISSING` naming the new digest.
- An approval request that isn't answered within `approvals.timeout_minutes` (10) produces `approval_expired`, then `incident_escalated`. **Never auto-approve.**

### 5.4 Guard chain (`domain/guards.py`, R4, Chain of Responsibility)

The order comes from `policy.yaml: guards:`. Each guard is a small class with `evaluate(action, ctx) -> GuardResult`, where `GuardResult = PASS | NEEDS_APPROVAL(reason, approver_role) | HOLD_UNTIL(t, reason) | REFUSE(reason, offer?)`. **All guards run** so the Guard Proof Card can explain every one. The combined outcome is: any REFUSE → refused; else any HOLD_UNTIL → held; else any NEEDS_APPROVAL → awaiting approval; else PASS.

| # | Guard | Fires when | Result | Can a human approval satisfy it? |
|---|---|---|---|---|
| 1 | `human_recency` | the target's last human change is `age ≤ 30:00` at the **replay clock** (D9 inclusive), or the principal is unknown/ambiguous | NEEDS_APPROVAL (L2), detail names principal, commit, commit/merge/sync times, age | yes |
| 2 | `emergency` | the change message matches `^EMERGENCY-` or has a `change_record` | NEEDS_APPROVAL (L2) | yes |
| 3 | `self_heal_ownership` | the action is **out-of-band** on a path a self-healing controller owns (exact owned path from fixture context, no global switch) | REFUSE + offer `open_revert_pr` (L1) | **no** |
| 4 | `sync_window` | a `deny` window is active at decision time | HOLD_UNTIL(window end, BST). Not an "active conflict" | n/a |
| 5 | `idempotency` | key already used | replay original result | n/a |
| 6 | `blast_radius` | scope > `auto_cap_routes` → approval; > `hard_cap_services` → refuse | NEEDS_APPROVAL / REFUSE | yes / no |
| 7 | `autonomy` | required level > effective level, or the kill switch is on | NEEDS_APPROVAL / REFUSE | yes / no |
| 8 | `approval` | no eligible, named, unexpired human approval of the exact digest + args | `APPROVAL_MISSING` naming the approver role | n/a |

Hard rules:
- Human approval **never** overrides REFUSE (controller conflict, disallowed tool, hard blast cap, invalid preconditions, kill switch).
- Recency and emergency are held **independently**: F shows both reasons, not one.
- The decision clock is `Clock.now()` = `context.decision_time` if present, else `window.end` (D6). Wall time is never used in a guard. Inject the clock in tests to hit 29:59 / 30:00 / 30:01.
- The domain never sees scenario letters, file names or fixture record IDs (D20). Guards read *facts*: principal, times, owned paths, windows.

**Expected outcomes the unit tests must reproduce** (oracle from `plan.md` §18, test-only, never runtime input):

| Case | Guard facts | Combined result |
|---|---|---|
| A | human change 10:00 old | NEEDS_APPROVAL (L2, platform) via recency |
| F | 22:00 old + `EMERGENCY-1142` | NEEDS_APPROVAL with **two** reasons |
| G | 34:00 old (recency PASS) + Argo owns `infra/mesh` | REFUSE from self-heal alone; offer Git PR |
| I | exactly 30:00 old | NEEDS_APPROVAL (inclusive boundary) |
| sync-window variant | deny window active | HOLD_UNTIL window end; no "conflict" wording |

### 5.5 Capability matrix (`domain/capabilities.py`, D21)

Identity comes from the `X-Demo-User` / `X-Demo-Role` headers, resolved **first**, server-side. The body is never trusted for the actor.

| Capability | sre | platform | owner | manager | agent |
|---|---|---|---|---|---|
| read everything | ✔ | ✔ | ✔ | ✔ | tools only |
| confirm/correct attribution | ✔ | ✔ | own service | — | propose only |
| create/edit plan | ✔ | ✔ | — | — | propose only |
| approve mesh/GitOps action | — | ✔ | — | — | ✘ |
| approve other L2 | ✔ | ✔ | — | — | ✘ |
| execute approved action | ✔ | ✔ | — | — | L3 allowlist only |
| autonomy / kill switch / takeover | ✔ | ✔ | — | — | ✘ (never raises) |
| close incident | ✔ | — | — | — | ✘ |

`403 FORBIDDEN_ROLE` names the capability **and the role that holds it**.

---

## 6. Contracts between 3A and 3B (agree at T0, then freeze)

| # | Contract | Provider → consumer | Shape |
|---|---|---|---|
| C1 | `AuditStore.append(stream_id, expected_version, events, outbox=())` | 3A → 3B, S1, S2 | one transaction; returns the new version; raises `ConcurrencyConflict` on a version clash |
| C2 | Outbox row kinds | 3A writes, 3B consumes | `execute_action {incident_id, plan_id, plan_digest, action_id, idempotency_key, approval_id}` · `saga_step {saga_id, step, key}` · `notify {event_id, channel}` · `run_agent {incident_id}` (S2) |
| C3 | `GuardChain.evaluate(action, ctx) -> list[GuardResult]` + `combine()` | 3A → 3B | pure; the worker calls it again immediately before the effect |
| C4 | Commands 3B dispatches back | 3B → 3A | `RecordReceipt`, `RecordVerification`, `EscalateIncident`, `RecordSagaStep` through `IncidentCommand.dispatch(cmd, actor={"id":"worker","role":"system"})` |

Contracts 3A **also** provides to Streams 1 and 2: every endpoint in `plan.md` §7.1, the `control` table (kill switch, autonomy) and `heartbeats` that S2's agent reads, and stable event types (`events.py`).

---

## 7. Workflow: what happens on each request

### 7.1 Every mutating handler (statement §12 order, `plan.md` §7.2)

```mermaid
sequenceDiagram
  participant UI
  participant LB as Traefik
  participant API as api-1/api-2
  participant CMD as IncidentCommand
  participant DOM as domain (lifecycle, guards, plan)
  participant PG as PostgreSQL
  UI->>LB: POST /incidents/{id}/actions (Idempotency-Key)
  LB->>API: forward (no retry middleware)
  API->>API: resolve actor from X-Demo-* headers
  API->>CMD: dispatch(ExecuteAction, actor)
  CMD->>CMD: 1. fields/types → 422 VALIDATION_ERROR
  CMD->>PG: 2. resolve incident/plan/action → 404 NOT_FOUND
  CMD->>PG: 3. INSERT idempotency ON CONFLICT → replay 200 / 409 KEY_REUSED
  CMD->>DOM: 4. capability + approval → 403 / 409 APPROVAL_MISSING
  CMD->>DOM: 5. lifecycle + guards → 409 INVALID_TRANSITION / RECENT_HUMAN_CHANGE / CONTROLLER_CONFLICT
  CMD->>PG: BEGIN; INSERT events; INSERT outbox(execute_action); UPSERT incident_view; COMMIT
  API-->>UI: 202 {action_id, status: queued} + X-Instance-Id
```

A refusal at any step from 3 on is **also** appended as `action_refused` (or `guard_rejected`) even though the state doesn't change. Adapter outage → `503 DEGRADED_DEPENDENCY` with the input preserved.

### 7.2 Idempotency (D14), the exact algorithm

```sql
-- inside the same transaction as the event append
INSERT INTO idempotency(scope, key, digest, status)
VALUES ($scope, $key, $digest, 'pending')
ON CONFLICT (scope, key) DO NOTHING
RETURNING key;
```
- **Row inserted** → first request: continue to steps 4–5, then update `status/result` in the same transaction.
- **No row returned** → `SELECT digest, status, result FROM idempotency WHERE scope=$1 AND key=$2`:
  - same digest → return the stored result (or `{status:"pending"}` if still pending) with **200**, and append `action_replayed` (a second audit row, no second effect);
  - different digest → **409 `IDEMPOTENCY_KEY_REUSED`**, and append `action_refused`.
- Scope = `incident:<id>:actions` (or `approvals`, `closure`), so keys can't collide across incidents.
- Digest = sha256 of the canonical command payload (not headers, not actor).
- Why this is safe across **two API processes**: the `PRIMARY KEY (scope, key)` is enforced by PostgreSQL, not by either process. Two simultaneous inserts serialise, one wins, and the loser sees the winner's row.

### 7.3 Event append with optimistic concurrency (D13)

```sql
BEGIN;
SELECT coalesce(max(version),0) FROM events WHERE stream_id=$1;   -- must equal expected_version
INSERT INTO events(stream_id, version, event_id, type, actor, occurred_at, payload, causation_id, correlation_id)
VALUES ($1, $expected+1, ...), ($1, $expected+2, ...);              -- UNIQUE(stream_id, version) guards races
INSERT INTO outbox(event_id, kind, payload) VALUES (...);           -- same transaction
INSERT INTO incident_view(...) ON CONFLICT (incident_id) DO UPDATE ... ; -- projection, last_seq updated
COMMIT;
```
A unique violation on `(stream_id, version)` raises `ConcurrencyConflict`. The command handler reloads the stream and retries once, then returns `409 INVALID_TRANSITION` with the current status. `occurred_at` = replay clock; `recorded_at` = wall clock (D6).

### 7.4 Projections and rebuild (`application/projections.py`)

- One pure function `apply(view, event) -> view` per projection (`incident_view`, history, trajectory index).
- `rebuild()` replays `events ORDER BY global_seq` into a scratch table, then compares `sha256` of canonical rows with the live table. **Equal checksums are the ES+CQRS proof.**
- `bus.py` (Observer): after commit, in-process subscribers (projections, notifier enqueue, alert hooks) react. No stage calls the UI.

### 7.5 The corrected-A slice through 3A (target by T+4)

1. `POST /runs {source:fixture, dataset:corrected/A, reading:corrected}` → `202 {run_id}`. The run row is stored, request rows go in via `COPY`, and an outbox `run_agent`/stages row is written (S1/S2 do the stage work).
2. Stages produce `incident_detected`, `indicator_computed`, `cause_attributed` (proposal).
3. SRE `POST /attribution {decision:confirm}` → `attribution_confirmed`; ATTRIBUTING→ATTRIBUTED→PLANNING.
4. Planner → `plan_proposed` with digest; the guard chain says recency 10:00 → `approval_requested` (platform); status AWAITING_APPROVAL. The card shows principal `farhana.akter@…`, `a41f9c2`, commit 01:55 / merge 01:55:30 / sync 01:56 BST, age 10:00.
5. SRE tries to execute → **409 `APPROVAL_MISSING`** naming role `platform` (event `action_refused`).
6. Platform `POST /approvals {plan_digest}` → `approval_granted`.
7. SRE `POST /actions` (key K) → 202, outbox `execute_action`. **Hand-off to 3B.**
8. 3B's worker → `action_executed` → VERIFYING → `recovery_verified` (SIMULATED).
9. SRE `POST /closure {rationale}` → checks VERIFYING + current verification → `incident_resolved` with budget consumed.
10. Restart api-1 and api-2 → `GET /incidents/{id}` and `/history/{id}` show every event.

### 7.6 Attribution review (R2 confirm, 3A part)

`POST /incidents/{id}/attribution {decision: confirm|correct|decline, candidate_id?, correction?, rationale}`:
- **confirm** → `attribution_confirmed`, ATTRIBUTING→ATTRIBUTED;
- **correct** → `human_corrected` with before/after, plus a row in `corrections` keyed by `(mechanism, protocol, reporter, ownership, field_path)` (D17, used by S2 for R14);
- **decline** → `cause_declined` → NEEDS_REVIEW.

The prior proposal is never overwritten.

### 7.7 Kill switch, autonomy, takeover

- `POST /control/kill-switch {on, rationale}` → `control.kill_switch` version++ and `kill_switch_changed`. The `autonomy` guard REFUSEs while it is on, and 3B's worker re-reads it before every effect.
- `POST /incidents/{id}/autonomy {level}`: clamped to `policy.autonomy.max_operator_settable`. The **agent actor can never raise it** (403).
- `POST /incidents/{id}/takeover` → `takeover`; the agent loop (S2) stops proposing for that incident.

---

## 8. Tasks, in order (with done criteria)

| # | Window | Task | Done when |
|---|---|---|---|
| A1 | T0→T+1 | Freeze contracts C1–C4 with 3B; add `ConcurrencyConflict` + any new error codes to `errors.py`; `002_*.sql` if `001` lacks something (e.g. `plans`, `approvals` projection) | contracts doc merged; 3B acknowledges in channel |
| A2 | T0→T+3 | `adapters/store/postgres.py`: `append`, `load`, idempotency insert/lookup, `rebuild()`; `adapters/clock/{wall,replay}.py` | integration test: 50 concurrent `append` on one stream → versions 1..50, no gaps; outbox rows = events that requested them |
| A3 | T+1→T+4 | `application/commands.py` with the §7.1 order; `capabilities.py`; API routes from `plan.md` §7.1 (mutating ones); `X-Instance-Id` on every response | each error code returned by a test; actor resolved before any data read |
| A4 | T+2→T+4 | `POST /runs` (COPY request rows, start stages), `GET /runs/{id}`; queries `GET /incidents…`, `/history/{id}` | corrected-A slice persists across an API restart |
| A5 | T+2→T+6 | `guards.py` (8 classes, order from YAML), `ladder.py`, `plan.py` (digest, edit → supersede, timeout → escalate) | one unit test per guard; 29:59/30:00/30:01; A/F/G/I combined; edit invalidates approval |
| A6 | T+4→T+6 | Kill switch, autonomy, takeover commands; `action_quota` (max 3/hour) | agent raise → 403; kill switch on → REFUSE in chain |
| A7 | T+4→T+8 | Projections + `rebuild()` checksum endpoint/CLI (`cli.py rebuild --verify`) | rebuilt checksum = live checksum |
| A8 | T+6→T+8 | Closure command: VERIFYING + current verification + `close` capability; reopen; recurrence link | closure without verification → 409 `VERIFICATION_REQUIRED`; new data after verification invalidates it |
| A9 | T+14→T+20 | ADR-001 (hexagonal + ports), ADR-003 (event store, outbox, idempotency across two APIs) | each ADR has decision, alternatives, consequences, **test proof** links |
| A10 | continuous | Integrator: merge small tested branches, run the full suite at each gate, keep `PROGRESS.md` truthful, own the freeze tag + final hash | nothing VERIFIED without command + exit code + evidence path |

---

## 9. Tests 3A writes

| Suite | File (proposed) | Asserts |
|---|---|---|
| unit | `tests/unit/test_guards.py` | each guard alone; combined A/F/G/I; all-guards-evaluated; REFUSE beats approval; injected Clock |
| unit | `tests/unit/test_plan.py` | digest stable under key order; edit → new digest → old approval superseded; timeout → escalate |
| unit | `tests/unit/test_ladder.py` | least-invasive rung per mechanism; skipped-rung reasons; unknown reversibility blocks auto |
| unit | `tests/unit/test_lifecycle.py` (exists) | extend: every legal and illegal pair, closure rules |
| unit | `tests/unit/test_capabilities.py` | every cell of the matrix; agent can't approve/close/raise |
| integration | `tests/integration/test_store.py` | append atomicity (kill mid-transaction → nothing visible), version conflict, outbox in same tx |
| integration | `tests/integration/test_idempotency.py` | same key + same payload → 200 original + `action_replayed`; different payload → 409; **concurrent same key on api-1 and api-2 → one outbox row, two audit rows**; same key after RESOLVED → original |
| integration | `tests/integration/test_validation_order.py` | a request wrong at steps 2 and 4 returns the step-2 error; idempotency checked before state |
| replay | `tests/replay/test_rebuild.py` | rebuild checksum equal after a full A run |
| architecture | `tests/architecture/test_domain_imports.py` (exists) | `guards.py`, `plan.py`, `ladder.py` import only the stdlib; no fixture IDs in `src/` |

---

## 10. Ideas borrowed from the reference repos (`docs/reference-ideas.md`)

| Idea | From | How 3A uses it |
|---|---|---|
| Named playbooks, not free commands | Robusta | The ladder is a closed set of typed rungs from `policy.yaml`. The API has no "run arbitrary action" route and the agent can't invent a rung. |
| Read-only by default; approvals are *our* job | HolmesGPT (its "tool execution safety" is a memory cap, not an approval gate) | Don't copy its remediation model. Approval binds an exact digest; the model is never an approver. |
| Deterministic analyser first, AI explains | K8sGPT | Guards are deterministic code. S2's model may propose a plan, but the guard chain and `combine()` decide. |
| Separate data model/API from UI | Pyrra | All decisions are server-side. The UI only renders `guard_results[]` and calls endpoints. |
| Runaway-agent fault flag (X2) | OTel Demo `flagd` | 3A adds `control.agent_runaway` and `control.llm_slow_ms` keys and the command to toggle them (S2 consumes them, 3B shows them on Platform health). |

---

## 11. Risks and mitigations (3A)

| Risk | Mitigation |
|---|---|
| Contract churn blocks 3B and Streams 1/2 | freeze C1–C4 at T0; additive changes only; announce first |
| A race on idempotency across two APIs | rely on the PK, never a read-then-write check; test with two real processes |
| Guard logic leaks scenario knowledge | facts-only inputs; CI grep for fixture IDs/letters in `src/` |
| Wall clock sneaks into decisions | the `Clock` port is mandatory in guard signatures; a test with a frozen replay clock far from now |
| Projections drift from events | rebuild + checksum in CI |

## 12. Environment note

`plan.md` §14 targets a Windows laptop (Path B: native binaries, Traefik, `.ps1` scripts). This machine runs **Linux**. 3A's code is OS-neutral (Python + PostgreSQL). Run PostgreSQL 17 natively or in Docker and apply `backend/migrations/001_init.sql`. Record the host path chosen in `PROGRESS.md`.

## 13. Hand-off report (per `AGENTS.md`)

For each task: requirement IDs, changed paths, commands + exit status, evidence path (`artifacts/evidence/<run>/manifest.json`), known gaps, next dependency (usually "3B worker consumes `execute_action`").
