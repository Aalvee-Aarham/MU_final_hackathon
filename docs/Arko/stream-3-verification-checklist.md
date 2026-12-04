# Stream 3 Verification Checklist (GitHub issue #3)

**Purpose:** check that **every** item in issue #3 (`docs/plans/stream-3-durable-ops-platform.md`) is really done, whether it was built by [3A: Durable Core and Safety](stream-3A-durable-core-and-safety.md) or [3B: Execution, Recovery and Platform](stream-3B-execution-recovery-platform.md).

**Rule (from `AGENTS.md`):** an item is **VERIFIED** only with a command, its exit code and an evidence path. Code inspection, a diagram or a screenshot alone is not proof. A failure is recorded honestly, never hidden. Never weaken a test to make it pass, and never edit official fixtures.

**How to use:** the reviewer is someone who did **not** write the code. For each row, run the check, fill in *Result* (PASS / FAIL / BLOCKED + reason) and *Evidence* (`artifacts/evidence/<run>/manifest.json`, test log, or SQL output file), then copy the outcome into `PROGRESS.md`.

Labels on every number (D23): `implemented`, `simulated`, `measured`, `proposed`, `not tested`.

---

## 0. Preconditions

| # | Check | How | Result | Evidence |
|---|---|---|---|---|
| 0.1 | Clean checkout builds | `git status` clean; `cd backend && uv sync` exits 0 | | |
| 0.2 | Lint/format clean | `uv run ruff check . && uv run ruff format --check .` → exit 0 | | |
| 0.3 | PostgreSQL 17 up, migrations applied | `psql -c "\dt"` lists `events outbox idempotency runs request_rows observations incident_view control heartbeats alerts action_quota …` | | |
| 0.4 | Host path recorded | `PROGRESS.md` names Path A (Docker+HAProxy) or B (native+Traefik) and the OS (this host is Linux; `.sh` script twins or Docker) | | |
| 0.5 | No scenario knowledge in `src/` | `grep -rnE "\b(a41f9c2|f3e8d21|d41c9e0|CHG-2207|EMERGENCY-1142|corrected/[A-H])\b" backend/src` → no matches (`EMERGENCY-` as a **pattern** in `policy.yaml` is allowed) | | |
| 0.6 | Architecture test | `uv run pytest backend/tests/architecture -q` → exit 0; a planted import violation makes it fail | | |
| 0.7 | Branches merged as small commits; no force push; no secrets | `git log --oneline`; `git log -p \| grep -iE "api[_-]?key\|secret\|password"` → none | | |

---

## 1. Task 1: Store, idempotency, lifecycle, API spine (owner 3A, target T+4)

| # | Check | How | Expected | Result | Evidence |
|---|---|---|---|---|---|
| 1.1 | Append is atomic with the outbox | `pytest tests/integration/test_store.py` | event + outbox row + projection in one tx; a kill mid-tx leaves none | | |
| 1.2 | Optimistic concurrency | same test: two appends with the same `expected_version` | one succeeds, one `ConcurrencyConflict`; versions have no gaps | | |
| 1.3 | Idempotent replay | `POST /actions` twice, same key + same body | 2nd → **200** with the original result; `events` gains `action_replayed`; outbox count unchanged | | |
| 1.4 | Key reuse | same key, different body | **409 `IDEMPOTENCY_KEY_REUSED`**; `action_refused` stored | | |
| 1.5 | Idempotency before state | replay after the incident is RESOLVED | 200 original (not 409 INVALID_TRANSITION) | | |
| 1.6 | Validation order §12 | `pytest tests/integration/test_validation_order.py` | fields → IDs → idempotency → role/approval → state; the first failing step wins | | |
| 1.7 | Demo identity + capability matrix | `pytest tests/unit/test_capabilities.py` + API calls with each `X-Demo-Role` | every matrix cell; 403 names the capability and the holding role; `agent` can't approve/close/raise autonomy | | |
| 1.8 | Run creation | `POST /runs {source:fixture,dataset:corrected/A}` → 202; `SELECT count(*) FROM request_rows WHERE run_id=…` | 30,000 rows (COPY); stages start | | |
| 1.9 | **Done gate:** the slice survives an API restart | run A to AWAITING_APPROVAL; kill both APIs; restart; `GET /history/{id}` | every event present, same order, same IDs | | |
| 1.10 | `X-Instance-Id` on every response | `curl -i` several routes | header present | | |

## 2. Task 2: Safety chain + ladder (owner 3A, target T+6)

| # | Check | How | Expected | Result | Evidence |
|---|---|---|---|---|---|
| 2.1 | Guard order from config | `config/policy.yaml: guards:` order = recency → emergency → self-heal → sync window → idempotency → blast → autonomy → approval; reordering YAML changes evaluation order in a test | | | |
| 2.2 | Each guard alone | `pytest tests/unit/test_guards.py -k single` | PASS / NEEDS_APPROVAL / HOLD_UNTIL / REFUSE each reached | | |
| 2.3 | Recency boundary (D9 inclusive), injected Clock | `-k boundary` | 29:59 hold; **30:00 hold**; 30:01 pass; unknown principal hold | | |
| 2.4 | **A** held | corrected A through the API | NEEDS_APPROVAL (L2, platform) at **10:00**; detail names principal, `a41f9c2`, commit/merge/sync times, age | | |
| 2.5 | **F** held | corrected F | held for **22:00** recency **and** `EMERGENCY-1142` (both reasons shown) | | |
| 2.6 | **G** refused | corrected G | recency **PASS** at 34:00; self-heal **REFUSE** alone; Git PR (L1) offered; approval can't override | | |
| 2.7 | Distinct 409s | API tests | `APPROVAL_MISSING`, `INVALID_TRANSITION`, `RECENT_HUMAN_CHANGE`, `VERIFICATION_REQUIRED` each returned with its own body | | |
| 2.8 | All guards evaluated | response/projection `guard_results[]` | 8 entries even when one REFUSEs | | |
| 2.9 | Plan digest | `pytest tests/unit/test_plan.py` | stable under key order; an edit → new digest → old approval superseded → execute gives `APPROVAL_MISSING` | | |
| 2.10 | Approval timeout | advance the replay clock past 10 min | `approval_expired` → ESCALATED; never auto-approved | | |
| 2.11 | Ladder least-invasive | `pytest tests/unit/test_ladder.py` | rung chosen per mechanism; skipped rungs have reasons; no restart of a healthy caller | | |
| 2.12 | Worker re-checks before effect | flip the kill switch after approval, before the worker claims | refused at execution; no plant change | | |
| 2.13 | Sync window | sync-window variant | HOLD_UNTIL window end (BST shown); wording never says "active conflict" | | |
| 2.14 | Kill switch / autonomy / takeover | API | events recorded; agent raise → 403; kill switch → REFUSE | | |

## 3. Task 3: Worker + outbox + R17 (owner 3B, target T+8)

| # | Check | How | Expected | Result | Evidence |
|---|---|---|---|---|---|
| 3.1 | `FOR UPDATE SKIP LOCKED` + lease | `pytest tests/integration/test_worker.py`, 2 workers, 20 rows | each row processed once; leases recorded | | |
| 3.2 | Lease reclaim | kill the worker holding a lease; wait > lease | another worker reclaims; `attempts` = 2 | | |
| 3.3 | Crash **before** dispatch | chaos `test_worker_before_dispatch` | exactly one effect | | |
| 3.4 | Crash **after** dispatch | chaos `test_worker_after_dispatch` | `inspect` finalizes; **no second effect**; one receipt | | |
| 3.5 | `/readyz` checks the DB | stop PG → `curl /readyz` | 503; `/healthz` still 200 | | |
| 3.6 | Two APIs behind an active LB | `curl -i http://127.0.0.1:8080/readyz` ×10 | `X-Instance-Id` alternates api-1 / api-2 | | |
| 3.7 | **Kill api-2: measured removal** | `scripts/kill-api 2` + 200 ms poll log | measured seconds recorded (expected ≈ 4 s, **report the actual value**); UI keeps working | | |
| 3.8 | Concurrent same key on both APIs | send the same key to `:8001` and `:8002` at once | **one effect, two audit rows** (`SELECT type,count(*) FROM events WHERE stream_id=… GROUP BY type`) | | |
| 3.9 | No retry middleware on the LB | inspect `infra/lb/dynamic.yml`; send a POST to a dying instance | not blindly replayed | | |
| 3.10 | Worker independence | stop the worker; queue an action; API reads still work; restart → the action runs once | | | |

## 4. Task 4: Simulated plant + verification (owner 3B, target T+10)

| # | Check | How | Expected | Result | Evidence |
|---|---|---|---|---|---|
| 4.1 | Plant calibrated from stored data | `pytest tests/integration/test_plant.py` | the pre-change config reproduces the baseline rate; the current config reproduces the incident rate; no scenario label read | | |
| 4.2 | Deterministic + seeded | run twice with the same seed | identical emitted windows | | |
| 4.3 | `provenance=simulated` everywhere | `SELECT DISTINCT provenance FROM observations WHERE source='plant'` | `simulated` only; UI badge visible | | |
| 4.4 | Exporter scraped | `curl 127.0.0.1:9464/metrics`; Prometheus query for a plant metric | present via the Collector `prometheus` receiver | | |
| 4.5 | Three independent facts | `pytest tests/unit/test_verification.py` | every cause × symptom combination; hold not met; regression; no-data → `unknown` | | |
| 4.6 | HTTP 200 ≠ success | apply returns 200 but the plant value is unchanged | `cause_removed=false`, no VERIFYING→RESOLVED | | |
| 4.7 | **A closes** | approve → simulated verify → human close | `incident_resolved` with budget consumed and actor/rationale; SIMULATED label | | |
| 4.8 | Closure refused without verification | `POST /closure` while EXECUTING | **409 `VERIFICATION_REQUIRED`** | | |
| 4.9 | New data invalidates verification | emit a regression window after verify, before close | closure refused again | | |
| 4.10 | **H escalates** | corrected H | prior value `0` → UH → verification fails → ESCALATED; **no retry loop**; history readable | | |
| 4.11 | **M** | advanced M | cause ✔ symptom ✘ → **held** load-shed/circuit-break proposed; no second revert; no close; escalate after 2 replans | | |

## 5. Task 5: R11 Git saga (owner 3B, target T+12)

| # | Check | How | Expected | Result | Evidence |
|---|---|---|---|---|---|
| 5.1 | Real local bare repo | `git -C runtime/gitops/infra-mesh.git log --oneline` | seeded history; HEAD holds the bad value | | |
| 5.2 | Field-level patch | dry-run on G | diff changes only the target field; untouched fields listed | | |
| 5.3 | Deterministic branch | `git branch -a` | `chabagan/<incident>/<hash>`; a duplicate request → same branch, no 2nd PR | | |
| 5.4 | Human approval of the exact diff | try approving as `sre` / `agent` | only `platform` can; the model never approves | | |
| 5.5 | CI checks | `pytest tests/integration/test_saga.py -k ci` | path allowlist, single field, YAML parses; a plain `git revert` is rejected | | |
| 5.6 | Merge, never force-push | `git reflog` on the bare repo | no forced update | | |
| 5.7 | **G** PR path works | full G run | refuse out-of-band → PR → approve → CI → merge → simulated sync → verify | | |
| 5.8 | **gitops-revert-conflict** | variant run | `CHG-2207` preserved in the merged file | | |
| 5.9 | **gitops-sync-window** | variant run | sync HOLD until window end; no "conflict" claim | | |
| 5.10 | **gitops-flux-slow** | variant run | hold > 10 min (replay clock); predicted regression of an out-of-band fix shown | | |
| 5.11 | Compensation in reverse | force a CI failure at step 5 | close PR → delete branch, each as a `saga_compensated` event | | |
| 5.12 | Resume after worker restart | kill the worker between steps 2 and 3 | resumes by inspection; no duplicate branch/PR | | |
| 5.13 | Simulated labels | UI saga timeline | "simulated: PR hosting / CI runner / controller" visible | | |

## 6. Task 6: R13 self-observability (owner 3B, target T+14)

| # | Check | How | Expected | Result | Evidence |
|---|---|---|---|---|---|
| 6.1 | Spans per stage/tool/LLM/saga step | Tempo search by `incident.id` | spans present with `run.id`, `instance.id` | | trace IDs |
| 6.2 | Metrics listed in `plan.md` §11.3 | Prometheus queries | each metric present | | |
| 6.3 | Logs sanitised | `grep` Loki output for keys/emails/prompts | none | | |
| 6.4 | Own SLO measured | `/platform/status` | measured value + window, not invented | | |
| 6.5 | `slo_page_burn` fires + clears | run A, then recovery | `alerts` row with `fired_at` and `cleared_at` (2 clean evaluations) | | |
| 6.6 | `worker_stall` (dead-man) fires + clears | stop the worker > 30 s, restart | fired by the **API watchdog** while the worker is dead; clears after 2 good checks | | |
| 6.7 | `controller_reverted_action` fires + clears | G out-of-band drift in the plant | fires on revert; clears when the PR is merged | | |
| 6.8 | Degraded labels | stop the Collector / LLM | labelled degraded; `/platform/status` readable | | |
| 6.9 | DB down → fail closed | stop PG | no action executes; read-only shown | | |
| 6.10 | Platform health page | UI | each alert's fire + clear history visible | | screenshot + SQL |

## 7. Task 7: Chaos suite + ADRs + C4 (owners 3B chaos/ADR-004/C4, 3A ADR-001/003; target T+20)

| # | Check | How | Expected | Result | Evidence |
|---|---|---|---|---|---|
| 7.1 | Chaos suite | `uv run pytest backend/tests/chaos -q` (stack up) | kill api-2; worker before/after; Collector 90 s; LLM down; DB down; kill switch mid-run all pass | | |
| 7.2 | Evidence manifests | `ls artifacts/evidence/*/manifest.json` | one per chaos/acceptance run with all required fields | | |
| 7.3 | ADR-001 hexagonal + ports | `docs/adr/001-*.md` | decision, alternatives, consequences, **test proof links** | | |
| 7.4 | ADR-003 event store / outbox / idempotency | `docs/adr/003-*.md` | same, links to tests 1.3, 1.4, 3.8 | | |
| 7.5 | ADR-004 how remediation avoids fighting GitOps | `docs/adr/004-*.md` | self-heal refusal + PR saga + sync windows + Flux hold, links to 5.x | | |
| 7.6 | C4 context + container match reality | compare `docs/c4/` with `runtime/pids.json` / running processes | both APIs, worker, PG, LB, Collector, 3 backends, plant, UI, adapters shown | | |

## 8. Task 8: Integration duty (owner 3A, continuous)

| # | Check | How | Result | Evidence |
|---|---|---|---|---|
| 8.1 | Full suite at every gate | `uv run pytest -q` log per gate (T+4, T+8, T+12, T+16, T+20) | | |
| 8.2 | `PROGRESS.md` truthful | every VERIFIED row has command + exit code + evidence path + commit | | |
| 8.3 | Contract changes announced first | channel log / commit messages before `ports.py` / `events.py` / migration edits | | |
| 8.4 | Freeze tag + final hash | `git tag` + hash recorded; nothing committed after freeze | | |

---

## 9. Acceptance checks Stream 3 owns (summary roll-up)

| Check | Rows above | Status |
|---|---|---|
| A safety + lifecycle (held → approve → verify → close) | 2.4, 4.7 | |
| F held | 2.5 | |
| G refused + PR path | 2.6, 5.7 | |
| H escalates, no loop | 4.10 | |
| B–E lifecycle (no page / scoped, no action) | run each; no plan executes | |
| M cause ✔ symptom ✘ | 4.11 | |
| R17 failover measured | 3.7, 3.8 | |
| Replay / idempotency | 1.3–1.5, 3.8 | |
| Restart persistence | 1.9 | |
| Three alerts fire + clear | 6.5–6.7 | |
| GitOps variants ×3 | 5.8–5.10 | |
| Closure refused without verification | 4.8 | |
| Projection rebuild checksum | `cli.py rebuild --verify` → equal | |

## 10. Checkpoint gates (from issue #3)

| Gate | Must be green | Status | Date/time (BST + UTC) |
|---|---|---|---|
| T+4 | §1 (store + API spine, slice persists) | | |
| T+6 | §2.3–2.7 (guards pass A/F/G) | | |
| T+8 | §3.6–3.8 (2 APIs + LB + worker; kill api-2 measured) | | |
| T+10 | §4.7, §4.10 (A closes; H escalates) | | |
| T+12 | §5 (Git saga) | | |
| T+14 | §6.5–6.7 (R13 alerts) | | |
| T+20 | §7 (chaos + ADRs + C4) | | |

## 11. Review red flags (any one means FAIL regardless of tests)

- State or approvals held in process memory, or a "fake" second API (two threads in one process).
- A decision path that reads a scenario letter, fixture file name or record ID.
- The wall clock used in a guard, or replay time shown as elapsed real time.
- A recovery shown as `measured` when it came from the plant.
- `RESOLVED` reachable without a verification record **and** a human closure.
- An LLM output that changes state or policy directly, or an agent that can approve.
- `git push --force`, a blanket `git revert`, or any write outside `runtime/gitops/`.
- Unknown/no-data shown as zero or healthy.
- A test weakened or an official fixture edited to make something pass.

## 12. Sign-off

| Part | Builder | Reviewer (did not write it) | Date (BST) | Commit |
|---|---|---|---|---|
| 3A Durable Core and Safety | | | | |
| 3B Execution, Recovery and Platform | | | | |
| Stream 3 overall (integrator) | | | | |
