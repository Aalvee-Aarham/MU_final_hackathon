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

## T4 — R14 correction reuse, demonstrated (R14, D17)

- `domain/attribution.py`: `matching_corrections` matches a stored correction to this case by its D17 key
  (mechanism, protocol, reporter, ownership, field_path, plus the object kind), never by commit ID; a key part the
  correction did not record does not constrain. Only matching corrections enter the prompt context. A match ranks its
  candidate first among the admissible ones and is recorded in `corrections_applied` with an `effect`
  (`ranking changed`, `consistent with the ranking`, `cited; the evidence gate still declines: ...`, or
  `not applied: ... Mechanism Signature Check`) and a claim "ranking changed because of correction COR-n by <actor>".
  Corrections never touch guards: they cannot revive a vetoed candidate or lift an evidence decline.
- `application/agent.py`: emits `correction_reused` per applied correction and records `context_corrections` (what
  the prompt carried); `investigate.py` passes them through; `entrypoints/pipeline.py` reads one row per active
  correction (key, actor, rationale) and stores `context_corrections` in `attribution_detail`.
- `tests/support/memory_store.py`: `corrections()` (the read the Postgres store already offers).
- Test (new): `tests/integration/test_correction_reuse.py`. Flow on the worker pipeline: J declines (no failure signal)
  and a human corrects it to the 200->60 pool cut; on `variant/gitops-revert-conflict` a scripted model that repeats a
  known mistake ranks the pending-limit change first, and the correction (same key: pool overflow, maxConnections,
  GitOps-owned, HTTP/1.1) is in the prompt and changes the ranking to a41f9c2; a J recurrence cites it but still
  declines; a rate-limit incident gets nothing. Evidence: `artifacts/evidence/r14-correction-reuse/manifest.json`.
  The model in this test is a labelled stand-in; the real model made the same mistake (see Evaluation below).
- `/calibration` already reports `correction_reuse` with its denominator (Stream 3 file, unchanged).

## T6 — ADR 005: runtime model guardrails outside the model

`docs/adr/005-runtime-model-guardrails.md` (one ADR 005: Stream 3 had written it during issue #6 from the merged code;
this branch first added `005-model-guardrails.md`, then folded its content into the existing file at the merge and
removed the duplicate). Updated for the bounded loop, the kill switch during a model call, `json_object` on Groq,
provider events, the code veto and grounded question, corrections never touching guards, and links to every test.
`PROGRESS.md` R14 and R15 rows and `docs/07` updated to VERIFIED with the tests and evidence.

## Evaluation and the fixes it found (R14; local labels, not official)

Runner (new): `backend/tests/eval/run_eval.py` (rules live, LLM live, or from recorded manifests), scored by
`application/calibration.py` against `backend/tests/eval/labels.yaml`; every metric carries its denominator.

Fixes found by the evaluation (generic rules, tests first in `tests/acceptance/test_part1_attribution.py` and
`tests/acceptance/test_attribution.py`):
- Window totals cannot place the onset (`application/evidence.py`): with Part I 5-minute totals the onset is only known
  to lie inside the window, so a change taking effect inside it is not "after the onset" (legacy A's a41f9c2 at 02:01
  was being ruled out); a gap note says so. A change after the window end is still ruled out.
- Partial ejection cites the remaining hosts' slow SERVER spans (`domain/mechanisms.py`, `SLOW_SPAN_MS`), so
  `variant/outlier-partial` meets the metric + span gate.
- When only the model declines over an admissible candidate, the operator question asks to confirm that candidate
  instead of saying "no change fits" (`domain/attribution.py`, seen on K in the real-model run).

| Run | case accuracy | attribution precision | correct abstention | false abstention | evidence paths | model top-1 |
|---|---|---|---|---|---|---|
| rules, before fixes (`eval-rules-20261204T145705Z`) | 32/35 | 23/23 | 9/9 | 3/25 | 188/188 | n/a |
| rules, after (`eval-rules-20261204T151221Z`) | 34/35 | 25/25 | 9/9 | 1/25 | 201/201 | n/a |
| real model R15 loop, before (`eval-manifests-20261204T151219Z`, runs `investigate-llm-*-20261204T145[2-7]*`) | 30/35 | 21/22 | 9/9 | 4/25 | 181/181 | 22/25 |
| real model R15 loop, after (`eval-manifests-20261204T151824Z`, runs `investigate-llm-*-20261204T15[1-5]*`) | 32/35 | 23/24 | 9/9 | 2/25 | 194/194 | 23/25 |

Remaining failures, explained, not hidden:
- `advanced/J` (both): the docs expect the 3-hour-old pool cut 0be7f11, but the fixture has no failure signal in any
  series (UO, overflow and 503 counters are zero; latency share flat). The system declines and asks which window holds
  the symptom. Label kept as the docs state it: a conflict between organizer documents and data, not resolved
  silently.
- `advanced/K` (model): the model ranked the flag first but chose to ask; a model's decline wins (it costs a question,
  never a wrong action). The question now asks to confirm the flag.
- `variant/gitops-revert-conflict` (model): the model picks the EMERGENCY change f3e8d21 (pending limit 1024->10);
  the label (§18) and the analyzer pick a41f9c2 (maxConnections 200->20). Telemetry shows both limits binding from
  01:35 (cx_overflow 10160, pending_overflow 9258), one minute after f3e8d21's sync, so the model's pick is the
  admissible alternative, not a vetoed one. A human correction fixes it on recurrence (T4 test).

Provider behaviour in the after run (118 model steps over 35 datasets, every step answered by a real model, no rules
fallback): Qwen answered 70; its 48 misses were HTTP 429 rate limits on every key slot (31) and the circuit opening
after them (17); zero `json_validate_failed` from Qwen. `gpt-oss-120b` answered 47 (one `json_validate_failed`),
Gemini 1. 14 runs carry a `provider_fallback` event.

Verification: `cd backend && CHABAGAN_NO_DOTENV=1 CHABAGAN_REASONING=rules uv run pytest -q` -> 485 passed,
15 skipped; `uv run ruff check src tests` clean; `cli fault-drill` -> all refused, 0 actions
(`fault-drill-20261204T151303Z`); `cli analyze` over all 35 datasets -> 0 failures. Evidence grep for key material
(`gsk_|Bearer |AIza`) over the new evidence: 0 matches.

Known gaps: `domain/events.py` (Stream 3) gained `provider_fallback`; Stream 3 to confirm. `ruff format` is not applied
in this repository (a check lists 54 files across all streams, this branch's files included); reformatting them would
be a cross-stream churn diff, so only `ruff check` is the gate here, and it is clean.
