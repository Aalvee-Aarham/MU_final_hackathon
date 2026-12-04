# Stream 3 — Durable Ops, Safety and Platform (integrator) (R2 confirm, R4, R5, R6, R11, R12, R13, R17)

**For:** teammate 3 (also the **integrator**) and their coding agent. **Parallel with:** Stream 1 (Observe/UI) and Stream 2 (Evidence and AI).
**Read first:** `AGENTS.md`, `plan.md` §4 (especially D5, D6, D9, D13–D16, D19, D21), §5, §6, §7, §8.6–8.8, §9, §11.3, §12, §14. Specs: `docs/requirements/R04.md`, `R05.md`, `R06.md`, `R11.md`, `R12.md`, `R13.md`, `R17.md`.
**Base app:** branch from `main` after the leader pushes it, as `stream-3-durable-ops`. Start PostgreSQL 17 (`plan.md` §14.2 step 1) and apply `backend/migrations/001_init.sql`.

## Mission

Make every decision **durable, replay-safe, guarded and verifiable**, and keep the platform up when things die. As integrator you also own the shared contracts, schema and API surface, `PROGRESS.md`, and merges.

## You own

- **Shared contracts:**
  - `backend/src/ops/domain/ports.py`, `events.py`, `errors.py`, `lifecycle.py`
  - `backend/migrations/`
  - `backend/src/ops/entrypoints/` (`api.py`, `worker.py`, `cli.py`, `bootstrap.py`)
- **Domain and application:** `domain/guards.py`, `ladder.py`, `plan.py`, `verification.py`; `application/stages.py`, `commands.py`, `queries.py`, `saga.py`, `projections.py`, `bus.py`
- **Adapters:** `adapters/store/`, `adapters/remediation/{plant,gitpr}/`, `adapters/notify/`, `adapters/clock/`, `adapters/otel/`
- **Config and infra:** `config/policy.yaml`, `config/adapters.yaml`, `infra/lb/`, `infra/compose.override.yml`, `infra/BINARIES.md`, `scripts/stack-up.ps1`, `stack-down.ps1`, `kill-api.ps1`, `collector-outage.ps1`
- **Docs:** `docs/adr/001`, `003`, `004`; `docs/c4/`; `PROGRESS.md`

Announce any contract change in the team channel **before** editing. Streams 1 and 2 call your API and ports.

## Interfaces you provide

- All HTTP endpoints in `plan.md` §7.1, following the validation order in §7.2 and the error codes in `errors.py`.
- `AuditStore.append(stream, expected_version, events, outbox)`: one transaction (D13), with projections rebuildable by checksum.
- `IncidentCommand.dispatch(command, actor)` for attribution confirm/correct, plan, approve, execute, verify, close, takeover, autonomy and kill switch.
- The `control` table (kill switch, autonomy) and `heartbeats`, which Stream 2's agent reads.
- A plant exporter on `127.0.0.1:9464/metrics` that Stream 2's Collector scrapes.

## Tasks, in order

1. **Store, idempotency, lifecycle, API spine (T0→T+4).**
   - `adapters/store/postgres.py`: append with expected version + outbox in one transaction; idempotency per D14 (same key + digest → 200 original + `action_replayed`; different digest → 409 `IDEMPOTENCY_KEY_REUSED`).
   - Commands in validation order.
   - Demo identity headers + capability matrix (`plan.md` §7.4).
   - Run (replay) creation that stores request rows via COPY and starts the stages.
   - *Done:* the vertical slice survives an API restart, and history shows every event.
2. **Safety chain + ladder (T+2→T+6).**
   - `guards.py`, in the fixed order from `config/policy.yaml`: recency (D9 inclusive ≤ 30:00, replay Clock per D6) → emergency → self-heal ownership → sync window → idempotency → blast radius → autonomy → approval. Each guard returns PASS, NEEDS_APPROVAL, HOLD_UNTIL or REFUSE.
   - Plan digest; editing invalidates approval; approval timeout → escalate.
   - Re-check everything in the worker immediately before the effect.
   - *Done:*
     - A: held at 10:00 (corrected).
     - F: held (22:00 + `EMERGENCY-1142`).
     - G: recency **passes** at 34:00 and self-heal REFUSEs, offering the Git PR.
     - The 29:59/30:00/30:01 tests pass.
     - Distinct 409s: `APPROVAL_MISSING`, `INVALID_TRANSITION`, `RECENT_HUMAN_CHANGE`, `VERIFICATION_REQUIRED`.
3. **Worker + outbox + R17 (T+4→T+8).**
   - `worker.py`: claim with `FOR UPDATE SKIP LOCKED` + lease, execute via `Remediation`, record a receipt, inspect after a crash (never blind-repeat).
   - `/readyz` checks the DB (exists).
   - Two API processes behind Traefik (`infra/lb/*.yml`, native) or HAProxy (Docker). `scripts/stack-up.ps1` per `plan.md` §14.5.
   - *Done:* kill api-2 and measure the LB removal time (expect ~4 s at 2 s × 2 checks); the UI keeps working. The same key sent concurrently to both APIs gives one effect and two audit rows. A worker killed mid-action loses nothing and duplicates nothing.
4. **Simulated plant + verification (T+6→T+10).**
   - `plan.md` §9: live/desired state, Argo backoff and Flux interval from fixture context, demand calibrated from stored telemetry (never scenario labels), `provenance=simulated`, emitting fixture-shaped windows plus `:9464/metrics`.
   - `verification.py`: `cause_removed`, `symptom_resolved` and `hold` as independent facts (§8.8). Closure needs VERIFYING + a verification record + a human closure.
   - *Done:* A reaches approve → simulated verify → human close with budget. H's prior value `0` → verification fails → ESCALATED, no retry, history readable. M: cause ✔ symptom ✘ → held load-shed, no loop.
5. **R11 Git saga (T+8→T+12).**
   - `adapters/remediation/gitpr`: local bare repo `runtime/gitops/infra-mesh.git` seeded from the fixture change history.
   - Steps per `plan.md` §12: field-level YAML patch → branch → PR record → human approval (platform role) → CI (policy tests on the diff) → merge (never force-push) → simulated sync → verify. Compensations run in reverse.
   - *Done:* G's Git PR path works; `gitops-revert-conflict` preserves `CHG-2207`; `gitops-sync-window` HOLDs without claiming a conflict; `gitops-flux-slow` holds > 10 min.
6. **R13 self-observability (T+10→T+14).**
   - OTel SDK spans per stage, tool, LLM call and saga step; metrics per `plan.md` §11.3; structured, sanitised logs.
   - The three alerts fire and clear: `slo_page_burn` (worker), `worker_stall` (API watchdog = dead-man, D19), `controller_reverted_action` (worker).
   - Own SLO measured. Degraded-mode labels when the Collector, a backend or the LLM is down. Actions fail closed when the DB is down.
   - *Done:* each alert's fire + clear history is visible on Platform health.
7. **Chaos suite + ADRs + C4 (T+14→T+20).**
   - `backend/tests/chaos`: kill api-2, kill the worker before and after dispatch, 90 s Collector outage, LLM down, DB down, kill switch during a run.
   - ADR-001 (hexagonal + ports), ADR-003 (event store, outbox, idempotency across two APIs), ADR-004 (**how remediation avoids fighting the GitOps controller**).
   - C4 context + container diagrams matching the running system.
8. **Integration duty (continuous).** Merge small tested branches. Keep `PROGRESS.md` truthful (nothing VERIFIED without a command, exit code and evidence path). Run the full suite at every gate. Own the freeze tag and the final hash.

## Acceptance checks you own

A–H safety and lifecycle outcomes (`plan.md` §18), M, R17 failover, the replay/idempotency tests, restart persistence, the three alerts, the gitops variants, and closure refused without verification.

## Checkpoints

- T+4: store + API spine; vertical slice persists.
- T+6: guards pass the A/F/G tests.
- T+8: 2 APIs + LB + worker; kill api-2 measured.
- T+10: plant + verification; A closes; H escalates.
- T+12: Git saga.
- T+14: R13 alerts.
- T+20: chaos + ADRs + C4.

## Rules

- No process-local truth: state lives in PostgreSQL, events are append-only, and a demo reset creates a new run.
- No raw cluster writes or shell for the runtime agent. A request returning 200 is not success; success is not recovery.
- Report per `AGENTS.md`.
