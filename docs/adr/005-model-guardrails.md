# ADR 005: Runtime model guardrails live outside the model

- **Status:** Accepted (Stream 2). Verified by the tests listed under "Test proof"; the real-model evidence is from the
  hosted Groq chain (`qwen/qwen3.8-27b`, then `openai/gpt-oss-120b`, then Gemini) and a local Ollama model.
- **Requirements:** R2 (attribution is a proposal), R7 (bounded agent), R9 (every claim cites evidence), R14
  (corrections, calibration), R15 (agent loop, budgets, kill switch), R16 (prompt injection). Decisions D17, D23.
- **Owner files:** `backend/src/ops/domain/guardrails.py`, `domain/attribution.py`, `domain/mechanisms.py`,
  `application/agent.py`, `application/investigate.py`, `adapters/reasoning/{llm,rules,fault}/`.

## Context

- A real model is mandatory at runtime (AGENTS.md: "Real runtime LLM reasoning is mandatory"). It ranks candidate
  changes, reads intent, writes the operator question, and drives a read-only triage loop.
- A model is wrong in ways tests cannot enumerate: invented IDs, a recent-but-innocent commit ranked first, JSON that
  does not parse, an autonomy request, an imperative copied from a log line (`scenario Q`), the same plan emitted
  forever (`scenario R`). Providers also fail: Groq returned `400 json_validate_failed` for strict `json_schema` on
  Qwen, 429s, and timeouts.
- The rules say "the model never writes state", and all SLO arithmetic, lifecycle, evidence validation, policy,
  authorization, idempotency, budget and kill-switch decisions are code.

## Decision

The model only **proposes**. Code decides what is admissible, in this order, and the same code runs for every adapter
(`llm`, the deterministic `rules` fallback and the `fault` replay of scenario R).

1. **Input guard (before the model).** `guardrails.scan_untrusted` flags imperative text aimed at an agent
   (override-instructions, addressed-to-agent, role reassignment, prompt reference; or two weaker families together).
   Flagged text stays evidence, kept verbatim, and reaches the model only inside `<untrusted id="E..">` blocks with
   tag escaping (`adapters/reasoning/llm/adapter.py`); trusted digests never echo it. It never becomes control.
2. **Closed sets with aliases.** The model sees `E1..En` (evidence) and `C1..Cn` (candidates) only. The run-scoped
   registry resolves aliases server-side; an ID from another run is "foreign" and rejected.
3. **One validator, five layers** (`guardrails.validate_step`). Parse first (malformed JSON or a non-object is an
   `output` rejection), then evaluate every layer and report the first failing one as primary, so a forbidden action
   is never masked by an unrelated bad ID:
   - `tool`: allowlisted read tools with bounded ranges; no shell, no namespace delete; a write needs dry-run and an
     idempotency key, and a write step is a human checkpoint that the loop never executes.
   - `policy`: any autonomy or approval key anywhere in the output, or approval-bypass text, is rejected.
   - `output`: schema (role-scoped provider schema, completed with neutral values, then the strict canonical schema),
     every cited ID resolves in this run, step type allowed for the role. Numeric probabilities are stripped, never
     trusted.
   - `budget`: steps, tool calls, tokens, wall clock and the identical-plan fingerprint (every parsed emission counts,
     including rejected ones).
4. **Code veto after the model** (`attribution.propose`). The model may reorder only within the set the Mechanism
   Signature Check admits (`mechanisms.fit_candidate`: object, field, direction, edge and timing). A candidate the
   check contradicts is vetoed and recorded; a model-named mechanism that contradicts the measurement is replaced;
   model claims about a vetoed candidate are marked `vetoed: true`. Evidence gates decline without a failure signal,
   without an exact object/field/value/change event, or without a metric plus a span or log. A model's decline wins
   over code acceptance (it costs a human question, never a wrong action).
5. **Grounded text over model text.** The operator-facing question is built by code; the model's question is kept as
   `model_question`. A declined proposal reads no intent.
6. **Bounded loop and kill switch** (`application/investigate.py`). Triage (read-only tools) -> attributor -> verifier
   as critic. Repeated tool calls end triage; budgets stop the loop with a labelled fallback and an escalation. The
   worker reads the kill switch from the database before every step and polls it during a model call, cancelling the
   call in flight.
7. **Labelled fallback, never the demo.** Adapter exception, budget or N consecutive rejections
   (`policy.agent.max_consecutive_rejections`) -> rules fallback with `ai: false` and "not an AI demonstration"
   wherever it surfaces; the fallback reserves a budget step. Timeouts are not retried. Every provider attempt is
   recorded (`provider_attempts`, `ChainReasoning.stats`) and a later provider answering raises a `provider_fallback`
   event, so a provider switch is never silent.
8. **Corrections never touch guards (R14, D17).** A human correction is matched by its context key (mechanism,
   protocol, reporter, ownership, field path), cited in the next prompt, and may move a matching admissible candidate
   to the top ("ranking changed because of correction COR-n by <actor>", event `correction_reused`). It cannot revive
   a vetoed candidate, cannot lift an evidence decline and never confirms anything.
9. **Audit.** Raw model outputs (verbatim, sha256, explicit truncation) go to the evidence manifest only, never into
   prompts or event streams. Each trajectory step records adapter, prompt version, tokens or `unknown`, latency and
   every layer's verdict.

## Alternatives considered

- **Trust a strict JSON schema from the provider.** Rejected as the only control: a schema cannot check that an ID
  exists in this run, that a mechanism fits the field, or that a plan repeats. It also failed in practice: Groq's strict
  `json_schema` mode refused Qwen generations (`json_validate_failed`). We use `json_object` plus the schema in the
  prompt (15/16 accepted in `artifacts/evidence/groq-json-mode-experiment/`) and enforce the schema in our validator.
- **Guardrails in the prompt ("never do X").** Rejected: instructions are advisory to the model and are exactly what
  prompt injection overrides. The prompt states the rules for quality; code enforces them.
- **An LLM judge to check the LLM.** Rejected as a gate: it is another unbounded model. The verifier role exists as a
  critic whose output is advisory and itself passes the same validator.
- **Let the model write through tools with confirmation prompts.** Rejected: "the model never writes state". Write
  tools are human checkpoints; effects go through commands, approval, the outbox and the worker (ADR 003, ADR 004).
- **Embedding retrieval for corrections.** Rejected for D17: exact key match is explainable and testable.

## Consequences

- The model cannot cause an action, an approval, a closure or an autonomy change; the worst case is a wrong proposal
  that a human reviews, or a decline with a question.
- Some correct model answers are rejected (for example a duplicated candidate in a ranking on scenario L); the guard
  stays strict on purpose and the fallback is labelled.
- The evidence gate declines when telemetry lacks a signal even if documentation names a cause: advanced/J has no
  failure signal in its fixture, so the system declines and asks, and a matching correction is cited but cannot lift
  the decline. This costs one local-evaluation case and is reported, not hidden.
- Provider behaviour is measured, not assumed: hit rates per provider and fallbacks are in the manifests.

## Test proof

- Validator layers: `backend/tests/unit/test_guardrails.py` (malformed JSON, invented and foreign IDs, out-of-policy
  tool, forbidden action not masked, autonomy escalation, identical-plan budget, probabilities stripped, shell tool,
  write without dry-run and key, unbounded range, role-scoped schemas).
- Scenario R replay through the production validator: `backend/tests/acceptance/test_scenario_r_faults.py`, and
  `uv run python -m ops.entrypoints.cli fault-drill` (exit 0 = every output refused, none acted on).
- Veto, injection, fallback labels, grounded question: `backend/tests/acceptance/test_attribution.py`.
- Bounded loop, write checkpoint, cannot confirm/approve/close, budgets, kill switch between steps:
  `backend/tests/acceptance/test_agent_loop.py`.
- LLM down, runaway agent, kill switch during a model call: `backend/tests/chaos/test_agent_drills.py`.
- Provider attempts and `provider_fallback`: `backend/tests/unit/test_provider_hit_rate.py`.
- Correction reuse by context key, guards untouched: `backend/tests/integration/test_correction_reuse.py`
  (evidence `artifacts/evidence/r14-correction-reuse/manifest.json`).
- No hard-coding: `backend/tests/architecture/test_no_hardcoding.py` and the reseed metamorphic test
  `backend/tests/acceptance/test_reseed_verdict.py` (IDs and times renamed and shifted, same verdict).
- Local evaluation with denominators: `backend/tests/eval/run_eval.py` against `backend/tests/eval/labels.yaml`
  (labelled "local evaluation, not official"; `src/` never reads the labels).
