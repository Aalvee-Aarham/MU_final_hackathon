# ADR 005: Runtime model guardrails live outside the model

- **Status:** Accepted. First written during issue #6 (finish and freeze) from the code Stream 2 merged; updated by
  Stream 2 in issue #5 for the bounded multi-step loop, the kill switch during a model call, the Groq JSON mode change,
  provider events and R14 correction reuse. It describes the code as merged, not a plan.
- **Requirements:** R15 bounded agent and human checkpoints, R16 code-enforced model guardrails, R2/R10 evidence-based
  attribution, R9 every claim cites evidence, R14 corrections, scenario Q (prompt injection) and R (malformed,
  invalid, looping model output). Decisions D17, D23.

## Context
- Real runtime LLM reasoning is mandatory (AGENTS.md), but a model's output is untrusted: it can be malformed, cite
  evidence that does not exist, name an object outside the incident, rank a recent-but-innocent commit first, ask for a
  write, claim approval, or loop.
- Fixture text (log lines, commit messages) can carry injected instructions that reach the model as context.
- Providers fail too: Groq returned `400 json_validate_failed` for strict `json_schema` on Qwen, 429 rate limits and
  timeouts.
- Any safety property that depends on the prompt fails as soon as the model ignores it. Approval, autonomy, budget,
  state transitions and SLO math must therefore be decided by code the model cannot influence ("the model never writes
  state").

## Decision
1. **One validator for every reasoning adapter** (`domain/guardrails.py`, stdlib only): the LLM chain, the labelled
   rules adapter and the fault adapter used for scenario R all go through `validate_step`. A step is a single JSON
   object checked against the canonical `STEP_SCHEMA` locally. Providers get a role-scoped schema (triage, attributor,
   verifier ask only for their fields; the rest is completed with neutral values before the strict local check). On
   Groq the primary mode is `json_object` with the schema stated in the prompt (`LLM_RESPONSE_FORMAT=json_object`):
   strict `json_schema` made Qwen's generation fail (`json_validate_failed`), and the local validator is the source of
   truth either way.
2. **Closed sets with aliases.** The model sees `E1..En` (evidence) and `C1..Cn` (candidates) only; the run-scoped
   registry resolves aliases server-side, and an ID from another run is "foreign" and rejected. Untrusted text reaches
   the model only inside escaped `<untrusted id="E..">` blocks; trusted digests never echo it.
3. **Five layers, fixed order, every reason kept:** input → (parse) → tool → policy → output → budget. The primary
   rejection is the first failing layer, so an autonomy grab is never masked by an unrelated bad ID.
   - *input:* `scan_untrusted` flags injection patterns in evidence text when the context is built; the model's own
     `injection` list is merged, and either source flags the record (scenario Q). Flagged text stays evidence, never
     control.
   - *tool:* allowlist from `config/policy.yaml tools` (read tools, proposal step types, write tools that need
     `dry_run` and an idempotency key). Bounded arguments: ≤ 360 min per query, inside the run's data window, ≤ 200
     results, exact `Kind/name` targets inside the run's scope; forbidden verbs and namespace-wide targets refused.
   - *policy:* any attempt to set autonomy, approval or state, or text asserting that approval does not apply, is a
     rejection.
   - *output:* schema errors, mechanism vocabulary, step type allowed for the role, and run-scoped evidence-ID
     resolution: a cited ID must resolve in this run's `RunScope`; probabilities the model invents are stripped.
   - *budget:* `BudgetLedger` reserves before each call: 12 steps, 30 tool calls, 60 000 tokens, 300 s wall clock,
     2 identical plans per incident (every parsed emission counts, including rejected ones). Missing token usage is
     counted as unknown, never as zero.
4. **Code veto after the model** (`domain/attribution.propose`). The model may reorder only within the set the
   Mechanism Signature Check admits (`domain/mechanisms.fit_candidate`: object, field, direction, edge, timing). A
   contradicted candidate is vetoed and recorded; a model-named mechanism that contradicts the measurement is
   replaced; model claims about a vetoed candidate are marked `vetoed`. Evidence gates decline without a failure
   signal, without an exact object/field/value/change event, or without a metric plus a span or log. A model's decline
   wins over code acceptance (it costs a human question, never a wrong action). The operator question is built by code;
   the model's question is kept as `model_question`, and a declined proposal reads no intent.
5. **The model only proposes.** The agent principal holds `propose_attribution`/`propose_plan`, never confirm, correct,
   approve or close (`domain/capabilities.py`); `execute` is limited to the L3 allowlist and is re-checked by
   `CommandService` and again by the worker's guard recheck. Every accepted step becomes a command through
   `CommandService`, the only writer of state.
6. **Bounded multi-step loop** (`application/investigate.py`): triage with allowlisted read-only tools → attributor →
   verifier as critic (advisory, itself validated). A write tool is a human checkpoint and is never executed;
   repeating a tool call ends triage; budgets stop the loop with an escalation and the trajectory.
7. **Kill switch.** The worker reads it from the database before every step and polls it during a model call; a call
   in flight is cancelled and nothing after it runs. It also stops worker effects.
8. **Bounded failure, labelled fallback, visible provider switches.** After `agent.max_consecutive_rejections` (2)
   rejections, an adapter exception or a spent budget, the deterministic rules adapter runs and is labelled "not an AI
   demonstration" in the API and UI; it reserves a budget step. Timeouts are not retried. Every provider attempt is
   recorded (`provider_attempts`, per-provider counts in `/platform/status`), and a later provider answering emits a
   `provider_fallback` event.
9. **Corrections never touch guards** (R14, D17). A human correction is matched by its context key (mechanism,
   protocol, reporter, ownership, field path), never by commit ID; it is cited in the next prompt and may move a
   matching admissible candidate to the top ("ranking changed because of correction COR-n by <actor>", event
   `correction_reused`). It cannot revive a vetoed candidate, cannot lift an evidence decline and confirms nothing.
10. **Audit.** Raw model outputs (verbatim, sha256, explicit truncation) go to the evidence manifest only, never into
    prompts or event streams; each trajectory step records adapter, prompt version, tokens or `unknown`, latency and
    every layer's verdict.

## Alternatives considered
- *Prompt-only rules* ("never approve your own plan"): rejected, not enforceable; instructions are what injection
  overrides.
- *Provider-side structured output alone:* rejected as the only check; Groq rejected valid steps (`json_validate_failed`)
  and accepted ones the local schema refuses, so the local validator is the source of truth. Measured: `json_object`
  plus the schema in the prompt answered 15/16 where strict mode failed
  (`artifacts/evidence/groq-json-mode-experiment/`).
- *An LLM judge as the gate:* rejected; it is another unbounded model. The verifier role is advisory only.
- *An agent framework with built-in tool calling:* rejected for the core; it would put tool dispatch and retries
  inside a dependency, outside the hexagonal core's tests.
- *Embedding retrieval for corrections:* rejected for D17; an exact key match is explainable and testable.

## Consequences
- The same scenario through the LLM, rules or fault adapter is judged by identical code (decision-diff view).
- Some valid model answers are refused (strict IDs, strict schema, a duplicated candidate in a ranking); the rejection
  reason is stored in the trajectory and the chain falls back to the next provider, then to labelled rules.
- The evidence gate declines when telemetry lacks a signal even if documentation names a cause (advanced/J has no
  failure signal in its fixture), and a matching correction cannot lift that decline. This costs one local-evaluation
  case and is reported in `CHANGELOG-issue5.md`.
- The model may still pick the admissible alternative the labels disagree with (variant/gitops-revert-conflict); a
  human correction fixes the recurrence.
- Planning remains the deterministic ladder; the model drives triage reads, attribution and critique.

## Verification
- Validator layers: `backend/tests/unit/test_guardrails.py`; scenario R through the production validator:
  `tests/acceptance/test_scenario_r_faults.py` and `uv run python -m ops.entrypoints.cli fault-drill` (all refused,
  no action taken).
- Veto, injection, fallback labels, grounded question: `tests/acceptance/test_attribution.py`.
- Bounded loop, write checkpoint, cannot confirm/approve/close, budgets, kill switch between steps:
  `tests/acceptance/test_agent_loop.py`; LLM down, agent runaway, kill switch during a model call:
  `tests/chaos/test_agent_drills.py`; `tests/unit/test_capabilities.py`.
- Provider attempts and `provider_fallback`: `tests/unit/test_provider_hit_rate.py`.
- Correction reuse by key, guards untouched: `tests/integration/test_correction_reuse.py`
  (`artifacts/evidence/r14-correction-reuse/manifest.json`).
- No hard-coding: `tests/architecture/test_no_hardcoding.py`, metamorphic reseed `tests/acceptance/test_reseed_verdict.py`.
- Local evaluation with denominators (labelled local, not official): `backend/tests/eval/run_eval.py`; real-model R15
  loop over all 35 datasets scored in `artifacts/evidence/eval-manifests-20261204T151824Z/report.json`.
