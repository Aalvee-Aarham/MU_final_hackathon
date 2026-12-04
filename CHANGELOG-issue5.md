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

Follow-up in T1 (same class, found while checking): **G** declined for the same "no supporting metric" reason. A
finding read only from sampled records (Part I) now cites the failing caller's user-visible error series
(`http_requests_errors_total{service=payments-api}` 4260/30000) without raising its strength: G -> `a41f9c2`, fit
weak, with a "Confirm:" question. Negative test: without any metric for the edge, G stays a decline.
`tests/integration/test_pipeline.py::test_declined_proposal_keeps_candidates_for_human_review` used G as its example
of a decline; it now uses `advanced/J` (same assertions) and a new test pins that G is proposed.

Known gaps: planning still needs a confirmed attribution (`application/commands.py`, Stream 3), so E's quarantine
needs a human to confirm `pod_crash` from the finding; C's EnvoyFilter workload binding is not in the evidence.

---

## T2 + T3 — R15 bounded multi-step agent and the kill switch mid-call (R15, R16)

- `backend/src/ops/application/investigate.py` (new): **triage -> attributor -> verifier**. Triage asks the model for
  one allowlisted read-only tool per step (`query_metrics`, `query_logs`, `get_trace`, `list_changes`,
  `get_revision`) over this run's collected telemetry (`EvidenceTools`, bounded by `tools.max_results`; summaries
  never echo untrusted text). A write tool is a **human checkpoint**: recorded, never executed. A repeated tool call
  ends triage. The attributor is the existing guarded turn with what triage read (`tool_results`). The verifier
  (critic) records `proposal.critic` (`ok` | `gap`, labelled; it never changes status). Every step goes through
  `validate_step` (5 layers) and becomes an `agent_step` event; `actions` is always empty.
- Before every step: kill switch read, budget step reserved (`config/policy.yaml` budgets: steps 12, tool calls 30,
  tokens 60k, 300 s). During a model call the kill switch is polled (`call_cancellable`); on a flip the adapter's
  `cancel()` **shuts the in-flight socket** (closing the httpx client does not interrupt a blocked read: measured),
  refuses retries, and the chain does not move to the next provider. No fallback model is called after a kill; the
  analyzer proposal is shown, labelled `ai: false`.
- `application/agent.py`: `attribute(..., extra_context, kill_switch, call)`; role task text for the attributor.
  `domain/attribution.py`: `AttributionProposal.critic`. `adapters/reasoning/rules`: `roles = ("attributor",)`.
- `entrypoints/pipeline.py`: the worker's attribute stage runs `investigate()` with the kill switch read from the
  DB `control` row before every step (unreadable row = treated as ON). `entrypoints/cli.py`: `attribute --loop`.
- `tests/architecture/test_no_hardcoding.py`: application may import `ops.application` (same layer).
- Tests (new): `tests/acceptance/test_agent_loop.py` (8: tools then propose then verify; tool results never echo
  untrusted text; write tool = checkpoint, not executed; the model cannot confirm/approve/close (policy layer);
  step budget stops and escalates with the trajectory, labelled fallback; repeated tool call; kill switch between
  steps; rules adapter runs the same loop without tools); `tests/chaos/test_agent_drills.py::test_kill_switch_mid_model_call`
  (real local HTTP endpoint holding the response 5 s: stopped in 0.64 s, 1 HTTP request, socket shut, model result
  unused, 0 actions; manifest `artifacts/evidence/chaos-kill_switch_mid_model_call/manifest.json`);
  `tests/integration/test_pipeline.py::test_pipeline_reads_the_kill_switch_from_the_store_and_calls_no_model`.

## T5 — Groq `json_validate_failed` on Qwen (root cause, fix, per-provider hit rate)

Measured (`qwen/qwen3.8-27b` on Groq, 8 datasets, one call per key, 429s skipped and not counted):

| Mode | Refused by Groq (`json_validate_failed`) | Passed our full validator |
|---|---|---|
| strict `json_schema` (before) | 7/16 | 9/16 |
| strict `json_schema` + schema in prompt | 6/16 | 10/16 |
| `json_object` without the schema in the prompt | 1/16 | 0/16 (missing fields) |
| **`json_object` + role schema in the system prompt (now)** | 1/16 | **15/16** |

Root cause: in strict mode Groq validates Qwen's output against the schema and the generation breaks right after
`{` (`failed_generation`: `{step"}}`, `{?"`, `{" 특가`, a looping `role_step_check_not_real_step...`). It does not depend
on context size (a 5 kB context failed, a 14 kB one passed). Baseline over all 35 datasets before the fix: Qwen
answered 21/35, `gpt-oss-120b` 14/35 (read from the run manifests in this session; those untracked manifests were
deleted in an over-broad cleanup and are not in the repo, so this baseline is reported, not re-checkable). The two
mode experiments are kept: `artifacts/evidence/groq-json-mode-experiment/` (script and both logs).

- `adapters/reasoning/llm/adapter.py`: the role schema is stated in the system prompt (`LlmSettings.schema_in_prompt`,
  `LLM_SCHEMA_IN_PROMPT=0` turns it off); the refused generation is kept in the error for diagnosis (never a key);
  every provider attempt is recorded (`last_attempt`: outcome, HTTP calls, latency); `ChainReasoning` keeps
  cumulative per-provider counts (`stats()`, `status()["hit_rate"]`, so `/platform/status` shows them) and puts
  `provider_attempts` in `last_meta`; the agent copies them into each trajectory step and emits `provider_fallback`.
- `domain/events.py`: `provider_fallback` (stream 2 addition, announced here). `.env.example`: primary
  `LLM_RESPONSE_FORMAT=json_object` with the measurement; the local `.env` value changed the same way (only that key).
- JSON mode does not enforce `maxLength`: our validator rejected over-long summaries on the real model, so each role
  now gets an explicit task line with a 200-character limit (the guard is unchanged).
- Tests (new): `tests/unit/test_provider_hit_rate.py` (6).

Verification: `uv run pytest -q` -> 480 passed, 15 skipped; ruff clean. Real loop runs:
`investigate-llm-advanced-I-20261204T145001Z` (before the role task lines: two triage steps rejected by the output
layer, over-long summary and a triage step trying to attribute), `investigate-llm-advanced-I-20261204T145033Z` and
`investigate-llm-corrected-B-20261204T145037Z` (every step answered by Qwen and accepted),
`investigate-llm-advanced-K-20261204T145050Z` (one attributor summary over 280 characters rejected and retried;
the verifier answered by `gpt-oss-120b` after Qwen failed).
