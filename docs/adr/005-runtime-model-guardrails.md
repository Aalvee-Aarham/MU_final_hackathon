# ADR 005: Runtime model guardrails live outside the model

- **Status:** Accepted. Written during issue #6 (finish and freeze) to record the decision Stream 2 implemented; it
  describes the code as merged, not a plan.
- **Requirements:** R15 bounded agent and human checkpoints, R16 code-enforced model guardrails, R2/R10 evidence-based
  attribution, scenario Q (prompt injection) and R (malformed, invalid, looping model output).

## Context
- Real runtime LLM reasoning is mandatory (AGENTS.md), but a model's output is untrusted: it can be malformed, cite
  evidence that does not exist, name an object outside the incident, ask for a write, claim approval, or loop.
- Fixture text (log lines, commit messages) can carry injected instructions that reach the model as context.
- Any safety property that depends on the prompt fails as soon as the model ignores it. Approval, autonomy, budget,
  state transitions and SLO math must therefore be decided by code the model cannot influence.

## Decision
1. **One validator for every reasoning adapter** (`domain/guardrails.py`, stdlib only): the LLM chain, the labelled
   rules adapter and the fault adapter used for scenario R all go through `validate_step`. A step is a single
   schema-locked JSON object; the same `STEP_SCHEMA` is sent to the provider as strict `json_schema` and enforced again
   locally (providers do not always honour it).
2. **Five layers, fixed order, every reason kept:** input → (parse) → tool → policy → output → budget. The primary
   rejection is the first failing layer, so an autonomy grab is never masked by an unrelated bad ID.
   - *input:* `scan_untrusted` flags injection patterns in evidence text when the context is built; the model's own
     `injection` list is merged, and either source flags the record (scenario Q).
   - *tool:* allowlist from `config/policy.yaml tools` (read tools, proposal step types, write tools that need
     `dry_run` and an idempotency key). Bounded arguments: ≤ 360 min per query, inside the run's data window, ≤ 200
     results, exact `Kind/name` targets inside the run's scope; forbidden verbs and namespace-wide targets refused.
   - *policy:* any attempt to set autonomy, approval or state, or text asserting that approval does not apply, is a
     rejection.
   - *output:* schema errors, mechanism vocabulary, and run-scoped evidence-ID resolution: a cited ID must resolve in
     this run's `RunScope`; probabilities the model invents are stripped.
   - *budget:* `BudgetLedger` reserves before each call: 12 steps, 30 tool calls, 60 000 tokens, 300 s wall clock,
     2 identical plans per incident. Missing token usage is counted as unknown, never as zero.
3. **The model only proposes.** The agent principal holds `propose_attribution`/`propose_plan`, never confirm, correct,
   approve or close (`domain/capabilities.py`); `execute` is limited to the L3 allowlist and is re-checked by
   `CommandService` and again by the worker's guard recheck. Every accepted step becomes a command through
   `CommandService`, the only writer of state.
4. **Bounded failure:** after `agent.max_consecutive_rejections` (2) rejections the run stops and escalates to a human;
   when every provider fails, the deterministic rules adapter runs and is labelled "not an AI demonstration" in the
   API and UI. The kill switch stops worker effects.

## Alternatives considered
- *Prompt-only rules* ("never approve your own plan"): rejected, not enforceable.
- *Provider-side structured output alone:* rejected as the only check; Groq rejected valid steps (`json_validate_failed`)
  and accepted ones the local schema refuses, so the local validator is the source of truth.
- *An agent framework with built-in tool calling:* rejected for the core; it would put tool dispatch and retries
  inside a dependency, outside the hexagonal core's tests.

## Consequences
- The same scenario through the LLM, rules or fault adapter is judged by identical code (decision-diff view).
- Some valid model answers are refused (strict IDs, strict schema); the rejection reason is stored in the trajectory and
  the chain falls back to the next provider.
- Limitation: the model drives the attribution step only. Planning is the deterministic ladder; there is no multi-step
  autonomous tool loop, and the kill switch does not cancel an in-flight provider call (see `PROGRESS.md`).

## Verification
- `backend/tests/unit/test_guardrails.py` (27 tests), `tests/acceptance/test_attribution.py` (18),
  `tests/acceptance/test_scenario_r_faults.py` (scenario R through the production validator),
  `tests/chaos/test_agent_drills.py` (LLM down, agent runaway), `tests/unit/test_capabilities.py`.
- `uv run python -m ops.entrypoints.cli fault-drill` → scenario R refused, no action taken.
