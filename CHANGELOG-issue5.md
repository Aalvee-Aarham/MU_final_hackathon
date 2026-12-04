# CHANGELOG — issue #5 (Stream 2 finish), branch `issue5`

Base: `main` @ `a25ac90`. Labels follow D23: implemented / simulated / measured / proposed / not tested.
Local evaluation labels live in `backend/tests/eval/labels.yaml` ("local evaluation, not official").

---

## T1 — Part I attribution quality: B, C, D, E, H (R2, R10)

**Expected behaviour (authoritative):** `reference/official/tests/acceptance/cases-part1.json` and plan §18.

| Case | Before (rules) | After (rules) | Why (generic rule, no scenario names) |
|---|---|---|---|
| B canary is failing | declined: "no change fits a failure of ledger-service itself" | `c0ffe42` `DestinationRule/ledger-service-canary` `subsets[canary]` v41->v42, mechanism `canary_failure`, strong | errors concentrate in one routed subset (4242/4242 canary vs 18/25758 stable, metric series) and the failing span/log names that subset; a DestinationRule for `<callee>-<subset>` whose `subsets[<subset>]` changed fits (exact tokens, no fuzzy match) |
| C mesh is shedding | declined: weak, "lacks a supporting metric" | `e19b7d3` EnvoyFilter `tokens_per_fill` 150->70, `local_rate_limit`, finding strong; question asks to confirm the filter's workload binding | the RL flag is now confirmed by `envoy_http_local_rate_limited` (MET-C4); the EnvoyFilter's workload selector is not in the evidence, so the fit stays weak and the operator is asked |
| D retries amplified it | declined with a weak retry candidate and a wrong reason | declined; `5d8e1aa` ruled out as "amplifier, not a cause"; finding shows 2400 of 32400 attempts are retries (load x1.08), 0 retry successes, 3 attempts per failed request, counters cited | retry-policy fields are amplifiers (`FieldRule.role`), never a cause |
| E one pod crashed | declined, "connection_termination on ? -> payments-api" | declined; mechanism `pod_crash`, pod `payments-api-7d9f8c6b5-x4k2p` named (CrashLoopBackOff, 7 restarts, not ready; 5 of 6 replicas ready: one replica, not the service); question offers quarantine/restart | failing records name exactly one pod and that pod crash-loops |
| H remediation failed | declined, generic | declined; `config_rejected` finding: ledger-service rejects `maxConnections=0`, 0 replicas ready; `b7a6c90` (0->20) ruled out as a **rollback hazard** (rolling it back restores the crash; running value differs from the revision); question says escalate, no automated rollback is safe | the callee logs the value it rejects; a change *to* that value is a cause (tested), a change *from* it is a hazard |

Changed paths:
- `backend/src/ops/domain/signals.py`: `SpanObs.attrs`, `SubsetObs`, `PodObs`, `Observations.subsets/pods/deployments`.
- `backend/src/ops/application/evidence.py`: confirming Envoy counters (rate limit, retry, timeout) read when present
  and never listed as unavailable; subset totals by `rollout`/`subset` label; pod and deployment health from
  kube-state metrics and crash-loop logs (text or attributes); span attributes kept.
- `backend/src/ops/domain/mechanisms.py`: mechanisms `canary_failure`, `pod_crash`, `config_rejected` (+ table rows);
  flag signatures confirmed by counters; `_refine` (config rejection, subset concentration, single crashing replica,
  retry amplification); field rules for `subsets[...]` and amplifier role; rollback-hazard fit.
- `backend/src/ops/domain/attribution.py`: specific questions for pod crash and rejected config; amplifier decline
  reason; `model_question` only for a real model (rules runs no longer print a "model question").
- `config/policy.yaml`: ladder family `config_rejected` (roll_back / open_revert_pr; skips retry and refresh).
  `canary_failure` and `pod_crash` families already existed. **Contract change (policy), announced here.**
- `backend/tests/eval/labels.yaml`: D and H `abstain` (were unlabelled), B mechanism `canary_failure`.
- Tests: `backend/tests/acceptance/test_part1_attribution.py` (10): oracle test per case plus negatives (no subset
  concentration -> no canary claim; no confirming counter -> C stays a decline; successful retries -> still only an
  amplifier; no pod evidence -> no replica named; a change *to* the rejected value -> proposed as `config_rejected`).

Verification: `cd backend && uv run pytest -q` -> 461 passed, 15 skipped; `uv run ruff check .` clean; `analyze` on
all 35 datasets exit 0; `fault-drill` all refused, 0 actions (`artifacts/evidence/fault-drill-20261204T143128Z`);
rules evidence `artifacts/evidence/attribute-rules-corrected-{B,C,D,E,H}-20261204T1431*`.

Known gaps: planning still needs a confirmed attribution (`application/commands.py`, Stream 3), so E's quarantine
needs a human to confirm `pod_crash` from the finding; C's EnvoyFilter workload binding is not in the evidence.
