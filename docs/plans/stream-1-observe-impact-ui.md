# Stream 1 — Observe, Impact and Operator UI (R1, R3, R8 + all UI pages)

**For:** teammate 1 and their coding agent. **Parallel with:** Stream 2 (Evidence and AI) and Stream 3 (Durable Ops, integrator).
**Read first:** `AGENTS.md` (contract), `plan.md` §1, §2, §4 (decisions D1–D24), §8.1–8.2, §8.5, §13, §18. Specs: `docs/requirements/R01.md`, `R03.md`, `R08.md`.
**Base app:** in the leader's tree. Branch from `main` after the leader pushes it, as `stream-1-observe-ui`. Run `uv sync` in `backend/` and `npm install` in `frontend/`. The organizer fixtures go in `reference/official/` (`plan.md` §14.7).

## Mission

Make the **"is it really burning?"** answer honest, configurable and visible, and build the screens judges will use. You own the numbers on the Overview and the whole UI.

## You own (only you edit these)

- `backend/src/ops/domain/slo.py` (already has R1 core + D7 tiers + budget; extend, don't rewrite), `counters.py`, `blast.py`, `severity.py`
- `backend/src/ops/adapters/fixture/` (compact + advanced readers), `backend/src/ops/adapters/config_yaml.py`
- `config/slo.yaml`
- `frontend/**`
- `scripts/reseed.py`, `scripts/evidence.py`
- Tests: `backend/tests/unit/test_slo*.py`, `test_counters.py`, `test_blast_severity.py`
- Docs: `docs/adr/002-slo-math-and-errata.md`

**Consume, don't edit (owned by Stream 3, the integrator):** `domain/ports.py`, `events.py`, `errors.py`, `lifecycle.py`, `backend/migrations/`, `entrypoints/api.py`. Ask Stream 3 for new endpoints or columns. Stream 3 adds routes that call your functions.

## Interfaces you provide

- `slo.evaluate(...) -> SloResult` and `slo.evaluate_tiers(...)` (exist; keep field names stable, since the UI and Stream 2 read them).
- `counters.evaluate_72h(series, cfg) -> {"availability": ..., "latency": ..., "merchants": {...}, "routes": {...}, "gaps": [...], "tiers": [...]}`.
- `blast.compute(graph, observations) -> {"services", "routes", "pods", "merchants", "user_visible": {...}, "internal": {...}, "amplification": {...}}` and `severity.classify(...) -> (severity, reason)`.
- An **anomaly trigger** for Stream 3's Observe stage: `{"service", "window", "kind": "availability|latency|pod|canary|merchant", "slo_result_id"}`.

## Tasks, in order ("done" means the test or check passes)

1. **R1 finish (T+1→T+4).**
   - Add the **metric-series path**: compute the same SLI from `metric_series` labels (`rollout`, `status`, `source`) without double-counting subgroups. Raise an `evidence_gap` dict when the two paths disagree; never average.
   - Expose `raw dashboard rate`, `canary health` and `shed rate` (already in `SloResult`).
   - *Done:* `test_slo.py` covers both paths for corrected A–E; 99.9%→99% gives A 142×→14.2×.
2. **Legacy reading (T+4).** Make the Part I fixtures (`A`…`H`) evaluate too, labelled "legacy". *Done:* B legacy 181/25,920 ≈ 7× produces tier watch decisions but no page.
3. **R3 blast and severity (T+4→T+8).**
   - Build the graph from the service directory (`context.services` / `edge_path`). Impact flows toward the edge only.
   - Compute retry amplification: internal attempt rate 3,600/32,400 = 11.11%, 3 attempts per failed request, load ×1.08. The budget is charged on 1,200 failures.
   - Apply D8 severity.
   - *Done:* E gives SEV-2 with the pod from the log line named; B gives SEV-2 canary; never widen by team or namespace; unknown IDs stay unknown.
4. **R8 72 h evaluator (T+8→T+12).** In `counters.py`:
   - Cumulative deltas with reset (`Δ<0 → Δ=value`). `null` means a gap: no-data alert, never zero. Gauges are not differenced.
   - Availability by reporter, with disjoint series only.
   - Latency SLI from `le` buckets / `_count`. Per-merchant (`M-1007`) and per-route (`/v1/payments/payout`) slices.
   - Low-traffic guard (`low_traffic` config). Occurrences vs timeslices.
   - Export OpenSLO v1 YAML plus Prometheus rules YAML, with a test that parses them.
   - *Done:* scenario N fires on latency and not availability; M-1007 is visible while the aggregate is healthy; the payout route's single failure does not page; the advanced I/J points 3920–3921 are reported as a gap.
5. **UI (start T+1 with the base page; full set by T+16).** Build every page in `plan.md` §13 against real endpoints only (TanStack Query polling):
   - Overview: exclusion waterfall, tier table with D7 labels and time-to-page.
   - Incident detail: Claim Ledger, ranked candidates, Evidence drawer, Guard Proof Cards, plan approve/edit/reject, Split-Verification Board, history.
   - Agent: trajectory scrubber, autonomy, kill switch, Decision Diff.
   - Replay lab with the Re-seed button.
   - SLO config edit → recompute.
   - Platform health.
   - Learn + `/evidence` matrix.

   Rules: BST times with UTC on hover; show `X-Instance-Id`; labels for SIMULATED, ESTIMATED, DEGRADED and UNAVAILABLE; never use green for missing data. Until Stream 3's endpoint exists, render a clear "not available yet" state. **No mock data.**
6. **Re-seed (T+12→T+16).** `scripts/reseed.py --seed N`: run `reference/official/tools/make_fixtures.py --seed N --out runtime/fixtures-seedN`, apply a consistent ID rename map, then replay with `CHABAGAN_FIXTURES=runtime/fixtures-seedN`. *Done:* the corrected A–E numbers are identical on seed 7, and a CI grep shows `backend/src` contains no fixture IDs or scenario letters used as keys.
7. **Evidence and ADR (T+16→T+20).** `scripts/evidence.py` writes `artifacts/evidence/<run>/manifest.json` (fields in `plan.md` §17), and the `/evidence` page reads them. Write ADR-002: SLO math, the errata reading, D6/D7, and the budget estimate.

## Acceptance checks you own (plan.md §18)

| Case | Must show |
|---|---|
| A | 4,260/30,000 = 14.2%, 142×; tier 1 `provisional_page`; clean prior 11.83×; time-to-page ≈ 6.1 min |
| B | 4,242 canary removed; 18/25,758 = 0.0699%; 0.70×; canary health 100% failing; SEV-2; no page |
| C | 9,000 shed (30% shed rate); 105/21,000 = 0.5%; 5×; tiers 3–4 `watch` |
| D | 2,400 retries removed; 1,200/30,000 = 4%; 40×; 11.11% / 3 / 1.08× shown with counters |
| E | 12/30,000 = 0.04%; SEV-2; pod named; blast radius = one replica |
| N | latency SLI fires; availability does not; two routes only |
| O (with Stream 2) | one incident; all observations kept |

## Checkpoints (match plan.md §16.2 gates)

- T+4: corrected A–E pass via both paths; Overview page live.
- T+8: R3 done; incident page shows the impact panel.
- T+12: R8 done; 72 h timeline.
- T+16: all pages wired; re-seed works.
- T+20: ADR-002 and the evidence page.

## Rules

- Never hard-code scenario IDs.
- Unknown stays unknown, never zero.
- All thresholds come from `config/slo.yaml`.
- Small, labelled commits only when the leader says so.
- Report per `AGENTS.md`: requirement IDs, paths, commands, exit codes, evidence, gaps.
