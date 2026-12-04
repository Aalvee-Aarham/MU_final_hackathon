# Local Rules-Led Reasoning Implementation Plan

> **For agentic workers:** Use the installed `executing-plans` skill for future task-by-task implementation after the user authorizes execution. Steps use checkboxes for tracking. This document authorizes no implementation, delegation, training, service startup, benchmark, commit or push.

**Goal:** Integrate local English reasoning into CHA-BAGAN OPS AI using deterministic algorithms, pretrained Smol through llama.cpp, constrained decoding and an optional pretrained Laya router, while preserving the complete guarded incident workflow.

**Architecture:** Retain the pure Python domain, existing eight-stage pipeline, shared PostgreSQL, transactional outbox, separate worker, two APIs and active load balancer. Smol interprets compact evidence and proposes attribution; Laya optionally chooses bounded evidence reads. Code validates evidence and controls every policy decision and effect; humans confirm, approve and close.

**Tech stack:** Existing Python >=3.12/uv, FastAPI/Pydantic at the boundary, psycopg/PostgreSQL, React/TypeScript/Vite, real OTel Collector + Prometheus/Loki/Tempo; native llama.cpp with SmolLM2-360M-Instruct GGUF; optional classic English Laya in Python. No fine-tuning or new agent framework.

**Spec:** This document records the accepted conversation decisions. Read it together with [AGENTS.md](AGENTS.md), [MASTER_PROMPT.md](MASTER_PROMPT.md), [plan.md](plan.md), [source precedence](docs/00-SOURCE-OF-TRUTH.md), [architecture](docs/02-ARCHITECTURE.md), [shared contracts](docs/03-DATA-API-CONTRACTS.md), and [R01–R17 specs](docs/08-TRACEABILITY.md). Organizer Part II takes precedence over Part I; this plan does not override official requirements.

**Snapshot:** 2026-12-04; branch `issue5`; inspected HEAD `794993c`. At planning start, the only untracked work was this document and `artifacts/reports/`. Other contributors have advanced the checkout during this conversation; reread status and relevant code before execution.

**Delivery state:** Planning only. No model downloaded, inference executed, training started, application implemented or comparative benchmark run by this planning task. No commits or pushes are permitted.

## Global constraints

- Preserve the user's **no commit / no push** instruction, including future task completion. It overrides the repository and skill defaults about frequent commits. Record reviewed local diffs instead.
- The earlier two-hour deadline is a pilot timebox, not an assertion that all remaining mandatory work fits in two hours. Mandatory safety prerequisites cannot be skipped to meet a demonstration schedule.
- R1–R17, corrected A–H, advanced I–R and all ten variants remain the target. Legacy A–H must remain explicitly labelled.
- Runtime decision logic must not branch on scenario names, fixture IDs, expected answers or generator branches. The adapter may select fixture files; the domain may not use their identity as an oracle.
- All arithmetic, missing-data behavior, policy, authorization, lifecycle, evidence validation, budgets, idempotency and kill-switch decisions remain code.
- Runtime AI must materially influence a validated attribution or plan; rules-only fallback and prose-only rewriting are not an AI demonstration.
- Use synthetic local targets only. Models have no shell, raw cluster writes, policy override, approval or closure authority. Every runtime write retains dry-run, idempotency and policy recheck.
- Preserve append-only observations, raw provenance, decisions and corrections. Persist UTC, display BST; operational deadlines/leases use the operational clock, not accelerated replay time.
- Human closure and R11 approval remain mandatory. HTTP 200 from an action is not recovery evidence.
- Shared PostgreSQL, event stream/outbox, separate worker, two API processes and active LB remain. No process-local approval or budget authority.
- Never weaken tests, alter official fixtures in place or manufacture measured evidence. Migrations and contract changes remain coordinator-owned.
- Confirm rulebook/development-method permission and actual freeze with the team leader before future engineering work. Those are not established by this document; no contest-compliance claim is made.
- Local mode must never silently call a hosted model. Gemini comparison is a separate, explicitly selected future benchmark operation with server-side credentials.
- Keep the illustrative dashboard below separate from evidence. Its values are presentation assumptions, not targets to force by changing labels, tests, timing or denominators.

## Review focus

1. Missing error metrics, partially covered windows and invalid histograms must never become healthy measurements or definitive pages. Tests belong to Task 1.
2. A truncated context can omit the true cause or a decisive contradiction. Compaction must disclose omissions and request evidence/review instead of forcing a candidate. Tests belong to Task 5.
3. A schema-valid model can cite real but irrelevant evidence. Cross-run IDs, semantic contradictions and mismatched candidate/evidence combinations still require code checks. Tests belong to Tasks 4 and 10.
4. Slow inference can exceed a worker lease; a restart must not reset budgets or create concurrent unguarded effects. Tests belong to Task 2.
5. A provider alias, unavailable local model or inherited hosted fallback can change what actually runs. Identity must be recorded, remote use blocked in local profiles and unavailable coverage honestly labelled. Tests belong to Tasks 3 and 10.

---

## 1. Conversation decisions and boundaries

| Topic | Accepted direction |
| :--- | :--- |
| Product | CHA-BAGAN incident commander for fictional Kolapata Pay; retain the existing operator application |
| Main strategy | Rules-led hybrid; minimize dependence on language interpretation without removing substantive runtime AI |
| Numerical engine | Python mathematical algorithms; explicit coverage and unknown values |
| Laya | Pretrained English checkpoint only; optional read-only investigation router; no fine-tuning |
| Smol | Pretrained SmolLM2-360M-Instruct through native llama.cpp; no training in the initial delivery |
| CDMs | Constrained decoding using supported JSON Schema/GBNF during Smol generation; not a third model |
| Browser | Chrome UI connecting to the existing backend and native local inference; not inference entirely inside the tab |
| AI authority | Suggest, rank, identify uncertainty and ask for a bounded read; code/humans control state and effects |
| Deadline | Aim for a narrow two-hour pilot after prerequisites; do not substitute a pilot for full acceptance |
| Benchmark comparator | Requested Gemini 3.5 Flash, with actual model identity verification before use |
| Presentation values | Illustrative overall accuracy 93.86%; local mean latency 0.60 s; local p95 1.40 s |
| Current authorization | Write this self-contained Markdown plan only; preserve chart files; no implementation/model calls/training/benchmark execution |
| Repository boundary | No commits or pushes; preserve other contributors' work and official sources |

The user initially wanted a fine-tuned browser-only Laya/Smol system. Research and the two-hour constraint narrowed that to stock models and native llama.cpp. The later request for a detailed plan supersedes the earlier chart-only document format; the chart itself remains unchanged and linked below.

## 2. Existing implementation and current gaps

### Reuse these components

| Area | Existing path | Current role |
| :--- | :--- | :--- |
| Math | `backend/src/ops/domain/slo.py`, `counters.py`, `blast.py`, `severity.py` | Request/metric SLI, tiers, budget, counter windows, impact and severity |
| Mechanisms/candidates | `backend/src/ops/domain/mechanisms.py`, `candidates.py`, `attribution.py` | Signature fit, exact identity, timing, candidate ordering, evidence veto and proposal |
| Evidence | `backend/src/ops/application/evidence.py` | `assemble_case(...)`, run-scoped evidence, normalized sources and gaps |
| Reasoning port | `backend/src/ops/domain/ports.py` | `Reasoning.step(context) -> str`; adapters return raw JSON for validation |
| Model boundary | `backend/src/ops/adapters/reasoning/llm/adapter.py` | `LlmSettings`, `LlmReasoning`, provider chain, HTTP cancellation and metadata |
| Rules/fault | `backend/src/ops/adapters/reasoning/rules/__init__.py`, `fault/__init__.py` | Labelled deterministic fallback and organizer faults through the production validator |
| Schemas/guards | `backend/src/ops/domain/guardrails.py` | `provider_schema(role)`, `validate_step(...)`, role normalization, IDs and budgets |
| Bounded loop | `backend/src/ops/application/investigate.py`, `agent.py` | Triage → attributor → verifier, read tools, fallback and trajectory |
| Composition | `backend/src/ops/entrypoints/composition.py`, `pipeline.py` | Construct adapters and invoke the worker's investigation |
| Durable workflow | `backend/src/ops/application/commands.py`, `execution.py`, `saga.py` | Human review, plans, approvals, worker, action receipt, saga and verification |
| Shared store | `backend/src/ops/adapters/store/postgres.py`, `backend/migrations/` | Transactions, control versions, events, idempotency and outbox leases |
| UI/API | `frontend/src/pages/AgentPage.tsx`, `Incident.tsx`, `Other.tsx`; `backend/src/ops/entrypoints/insights.py` | Agent metadata, incident controls, trajectory, platform and calibration |
| Evaluation | `backend/src/ops/application/calibration.py`, `backend/tests/eval/run_eval.py`, `labels.yaml` | Existing local scoring and per-case evaluation; labels stay outside runtime |
| Startup | `scripts/demo-up.sh`, `stack-up.sh`, `_lib.sh`, `demo-down.sh` | Native PG/telemetry/APIs/worker/LB/UI orchestration |

The rules adapter already ranks viable analyzer candidates and asks an operator when none fit. It declares `roles = ("attributor",)` and `ai=False`; it does not itself provide an LLM tool loop or independent critic. Reuse it rather than build a new general-purpose rules engine.

### Rechecked concerns, not assumed historical failures

These statements are based on static inspection at the snapshot. No fresh application tests were run in this planning turn.

| Concern | Current evidence | Required treatment |
| :--- | :--- | :--- |
| Missing error metric becomes zero | `slo.py:evaluate_metrics` filters null values and sums an empty error population | Task 1: distinguish explicitly observed zero from missing/null errors |
| Coverage does not gate R8 tiers | `counters.py:_evaluate` records covered minutes but supplies non-null partial rates to `evaluate_tiers` | Task 1: validate coverage for each long/short window independently |
| Invalid histogram can still evaluate/page | `_latency` returns data with invalidity metadata; `evaluate_72h` evaluates it | Task 1: invalidate affected latency windows and suppress unsupported triggers |
| Post-review guard result ignored | `saga.py:Saga._after_review` obtains `recheck` but does not test `check["ok"]` before CI/merge | Task 2: honor refusal/hold immediately before effects |
| Tool count reserved twice | `guardrails.py:validate_step` and `investigate.py` both reserve a tool call | Task 2: one dispatch reservation owner and boundary tests |
| Agent budget resets on replay | `pipeline.py` constructs a fresh `BudgetLedger` for each invocation | Task 2: durable reservations/consumption, including interrupted calls |
| Lease renewal not integrated | Executor claims a default 30-second lease; store exposes `renew_lease` | Task 2: maintain ownership during long work, stop safely on lease loss |
| Receipt scope: earlier defect fixed | Plant now keys receipts with `_entry(incident_id, idempotency_key)`; worker regression exists | Preserve existing fix and test; do not reimplement the obsolete bare-key behavior |
| End-to-end live starts unavailable | `application/runs.py:RunService.start` explicitly rejects `source="live"` | Task 9: wire through a typed loader; do not market re-run queries as full live ingestion |
| Verification narrower than target | Current plant-driven verification centers on availability | Task 8: latency/merchant/route relevance and coverage must be included |
| Evidence scoring overclaims support | `tests/eval/run_eval.py:outcome_from` uses `rec is not None` for both resolution and support | Task 10: separate identifier resolution and semantic support |
| Architecture exception | `application/observe.py` imports adapters; architecture test records this as debt | Task 9: move concrete assembly to entrypoints and use typed inputs |

Earlier in this conversation a targeted suite reported 123 passed / 1 skipped and small probes reproduced the three arithmetic issues. That run preceded later merges. It is historical context only, not validation of HEAD `794993c`, this plan or any proposed local model integration.

## 3. End-to-end architecture

```mermaid
flowchart LR
    U[Operator in Chrome] --> LB[Active readiness-checking LB]
    LB --> A1[API 1]
    LB --> A2[API 2]
    A1 --> DB[(Shared PostgreSQL)]
    A2 --> DB
    W[Separate leased worker] <--> DB
    W --> C[Pure Python math, graph and rules]
    C --> R[Guarded investigation]
    R --> L[Optional English Laya: read routing]
    R --> S[Smol through localhost llama.cpp]
    S --> G[Constrained JSON generation]
    G --> V[Code evidence and policy validation]
    V --> DB
    DB --> H[Human confirmation and approval]
    H --> E[Guarded plant or Git PR saga]
    E --> F[Post-action verification and human closure]
    T[Fixture replay and synthetic exporter] --> O[Real OTel Collector]
    O --> P[Prometheus]
    O --> K[Loki]
    O --> Q[Tempo]
    W --> P
    W --> K
    W --> Q
```

| Stage | Decision owner | Model contribution |
| :--- | :--- | :--- |
| Collect | Typed adapters | None |
| Observe | Math/exclusion/window algorithms | None |
| Correlate | Evidence joins, exact identities and dependency graph | Laya may select an extra allowlisted evidence read |
| Attribute | Code admissibility + model proposal + human confirmation | Smol interprets semantic evidence, reorders grounded candidates or abstains |
| Decide | Configured ladder and eight guards | Model may explain intent/uncertainty; cannot authorize an effect |
| Remediate | Commands, exact-digest approval, worker and saga | No direct model writes |
| Verify | Current desired/live state, relevant post-action SLIs and hold | Existing bounded critic may identify a missing proof; cannot declare recovery |
| Learn | Immutable corrections, structural retrieval, local calibration | Relevant corrections inform later reasoning; no training required |

The local profile retains triage, attribution and reflection. With Laya triage, Smol will normally serve attribution and the existing conditional verifier: potentially **two generative calls plus Laya**, not the chart's assumed one call. Without Laya, the existing Smol-only loop may make three or more bounded calls including reads/retries. Record actual calls; do not delete reflection just to match the illustrative chart.

## 4. Model, runtime and configuration decisions

### Profiles — proposed configuration addition

Add `reasoning_profile` to `config/adapters.yaml` with exactly `hosted`, `local_smol` or `local_hybrid`; preserve default `hosted` until the local smoke gate passes. Keep existing `reasoning: llm | rules | fault` semantics and `CHABAGAN_REASONING=rules` for hermetic tests. Unknown profile values fail validation.

- `hosted`: retain existing explicit provider-chain behavior.
- `local_smol`: existing `LlmReasoning` for all supported loop roles, using localhost only; rules/manual review on failure.
- `local_hybrid`: a role-dispatch wrapper uses Laya for triage and Smol for attribution/verifier; failed Laya routing is recorded and falls back to local Smol triage, never a hosted endpoint.
- `reasoning=rules` or `fault`: preserve current adapters; profile cannot turn them into a real-AI claim.

The current `_reasoners()` gates on `CHABAGAN_REASONING == "llm"`; do not introduce `CHABAGAN_REASONING=local_hybrid` without changing and testing that contract. The profile belongs inside composition, not a fixture-dependent branch.

### Smol/llama.cpp

Use the published `HuggingFaceTB/SmolLM2-360M-Instruct-GGUF` Q8_0 artifact initially. Record the actual artifact name, source revision, SHA-256, license, runtime release/build and hardware backend at acquisition. No invented pins. Q8_0 is the initial compatibility/quality choice; compare a supported Q4 artifact later as an ablation, not an assumed equivalent.

Future local environment, never containing hosted credentials:

```dotenv
LLM_BASE_URL=http://127.0.0.1:8081/v1
LLM_MODEL=smollm-local
LLM_API_KEY=
LLM_API_KEYS=
LLM_RESPONSE_FORMAT=json_schema
LLM_REASONING_EFFORT=
LLM_SCHEMA_IN_PROMPT=1
LLM_MAX_TOKENS=768
LLM_TIMEOUT_SECONDS=45
```

Local constructor must reject non-loopback URLs and must not instantiate any `LLM_FALLBACK_*` hosted provider, even if inherited environment variables exist. Keep deterministic fallback clearly labelled. Do not edit the user's real `.env` or print keys as part of planning.

Future command example, to be checked against the acquired binary's `--help` before execution:

```bash
llama-server -m runtime/models/smollm2-360m-instruct-q8_0.gguf --alias smollm-local --host 127.0.0.1 --port 8081 -c 4096 -np 1 -t 4
```

Port 8080 already belongs to the app LB. Use one local inference slot initially; inspect available CPU/GPU support before selecting acceleration. Bind to loopback. Model download is an explicit setup action, not a hidden startup side effect. Native llama.cpp is not a Chrome-tab inference runtime.

### Laya

Select the explicit classic English checkpoint `convaiinnovations/laya`, not the multilingual router or newer Vega reader path. The researched classic model is approximately 421M parameters with a 512-token total / 192-token head configuration. Those limits include the rendered questions/options; they do not leave 512 tokens for incident state.

Use one fixed question over `metrics`, `logs`, `trace`, `changes`, `revision`, `ready`, `review`. State supplies compact signal availability, observed mechanism clues and gaps; code maps the chosen semantic key to a typed read or checkpoint. Never let Laya generate selectors, arbitrary tool names, target values or policy decisions. Do not treat its confidence as calibrated incident accuracy.

Install Laya only in an optional dependency group after checking compatibility with the locked Python environment. Import/load it lazily inside its adapter; ordinary application imports and rules tests must work without Torch/Laya. Pin actual tested package/checkpoint revisions. Keep the already-working Smol-only path if installation or task accuracy is unacceptable. No Laya ONNX export, quantization or fine-tuning is required for the native pilot.

### Context and generation budget

Proposed initial local limits: 4,096 runtime context tokens; target at most 1,024 user-context tokens; at most 768 generated tokens; timeout 45 s; one inference slot. System prompt, schema, tool results and output all count toward the real context limit. Use llama.cpp tokenization at the adapter boundary to check the actual complete prompt; character counts are diagnostics only.

Preserve the configured platform ceilings (12 steps, 30 tools, 60k tokens, 300 s, repeated plan limit 2, 3 actions/hour) until a separately reviewed policy change; local call limits may be stricter but cannot bypass those ceilings. Unknown token usage stays unknown and triggers conservative admission based on requested maximum output where necessary.

## 5. Trust boundaries and proposed interfaces

All names below are proposed additions unless explicitly identified as existing. Keep framework/runtime dependencies in adapters and composition.

| File | Proposed interface | Responsibility |
| :--- | :--- | :--- |
| Existing `domain/guardrails.py` | `provider_schema(role: str | None)` and `validate_step(...)` remain canonical | Do not replace production guardrails with decoder constraints |
| New `adapters/reasoning/llm/schema.py` | `constrained_schema(role: str, context: Mapping[str, Any]) -> dict[str, Any]` | Deep-copy canonical role schema; constrain visible candidate/evidence aliases and allowed read tools |
| New `adapters/reasoning/llm/context.py` | `compact_context(context: Mapping[str, Any], *, max_candidates: int = 5, max_records: int = 20, text_chars: int = 240) -> dict[str, Any]` | Deterministic loss-aware projection; preserve canonical fields and untrusted separation |
| Existing `LlmReasoning` | `request_body(context: dict[str, Any]) -> dict[str, Any]` | Use local compaction/schema only for explicitly selected local profile |
| New `adapters/reasoning/laya/adapter.py` | `LayaTriage.step(context: dict[str, Any]) -> str`; `cancel() -> str` | Encode stock typed decision as the existing triage JSON contract; report true metadata |
| Existing `application/investigate.py` | `build_read_options(case: Case) -> dict[str, dict[str, Any]]` | Produce available semantic read keys with actual tool names/arguments from the full case, before prompt compaction |
| New `adapters/reasoning/hybrid.py` | `HybridReasoning(triage: Reasoning, smol: Reasoning)`; `step(context: dict[str, Any]) -> str`; `cancel() -> str` | Role dispatch, preserve selected child metadata and cancellation |
| Existing `entrypoints/composition.py` | `reasoning_adapter(name: str | None = None)` | Construct profiles; validate locality and block hosted fallthrough |
| New `application/agent_budget.py` | `PersistentBudgetLedger`, matching `BudgetLedger` public methods | Durable atomic reservation and consumption through store ports |
| Existing `application/execution.py` | `Executor.run_once()` | Renew owned leases while handling a row; stop late results when ownership is lost |
| New `tests/eval/benchmark.py` | `main(argv: list[str] | None = None) -> int` | Explicit offline-only evaluation entry point; never imported by runtime |

Compaction must retain incident clocks/protocol/mesh mode, relevant findings, exact candidate fields and effective times, supporting and contradictory references, source coverage, explicit gaps and matching corrections. Preserve `signed: false`, null/missing distinctions, and original evidence in storage. Hide analyzer scores/ranks from the model as the current renderer does.

Allow at most five visible viable candidates initially and include relevant ruled-out alternatives within the record budget. Report omitted candidate/evidence counts in `context_limits`; if omitted evidence could determine the winner, obtain a bounded read or request review. Candidate choice may remain contested even if only one visible candidate remains. Do not silently truncate decisive facts.

Derive decoder enums from the exact compact packet the model sees, not all aliases in storage. Distinguish candidate aliases from evidence aliases; include only actual run-scoped IDs. With no candidates, remove `propose_attribution` from allowed steps and require a targeted review response; with no evidence, require empty citation arrays. Build schemas without unsupported empty enums. Backend validation still rejects duplicates, irrelevant citations and cross-field contradictions.

`build_read_options` supplies `read_options` in triage context as semantic key → `{tool, args}`. Construct these from the complete case, using actual normalized IDs and `case.window`, not from a truncated model summary. Include only constructible reads; Laya sees brief option descriptions and selects a key, then its adapter copies the corresponding server-built tool/arguments into canonical triage JSON. `ready` and `review` map to stop and ask-operator without a tool. Input permutation must not change selection of the representative read option; use stable normalized record ordering. This is read-only evidence selection, not a new unrestricted query interface.

## 6. File ownership and change surface

No new repository, worktree or migration is created by this planning task. Future execution should assign one coordinator for shared contracts and migrations. Names of new files are locked below so an implementer does not scatter responsibilities.

| Responsibility | Existing files to modify | New files, only during future implementation |
| :--- | :--- | :--- |
| Arithmetic correctness | `domain/slo.py`, `domain/counters.py`, their unit tests | None required |
| Safe work and budgets | `application/saga.py`, `execution.py`, `investigate.py`, `domain/guardrails.py`, `entrypoints/pipeline.py`, `tests/support/memory_store.py` | `application/agent_budget.py`, `tests/integration/test_agent_budget.py` |
| Local profile | `entrypoints/composition.py`, `adapters/reasoning/llm/adapter.py`, `config/adapters.yaml`, `.env.example` | `tests/unit/test_local_reasoning.py` |
| Constrained local context | `adapters/reasoning/llm/adapter.py`, prompts, guardrail/adapter tests | `adapters/reasoning/llm/schema.py`, `context.py`, `prompts/system_local_v1.md`, `tests/unit/test_local_context.py` |
| Optional routing | Composition, `backend/pyproject.toml`, `backend/uv.lock` | `adapters/reasoning/laya/__init__.py`, `laya/adapter.py`, `reasoning/hybrid.py`, `tests/unit/test_laya_reasoning.py` |
| Relevant recovery verification | `domain/verification.py`, `application/execution.py`, current verification/worker tests | None unless the existing typed result needs a small explicit extension |
| Live parity | `application/runs.py`, `observe.py`, `entrypoints/pipeline.py`, `composition.py`, `adapters/telemetry/live.py`, live tests | `tests/integration/test_live_pipeline.py` |
| Operator visibility | `entrypoints/insights.py`, `application/platform.py`, `frontend/src/api.ts`, `pages/AgentPage.tsx`, `App.tsx`, `pages/Incident.tsx` | None required |
| Benchmark/report | `application/calibration.py`, `tests/eval/run_eval.py`, calibration tests | `tests/eval/benchmark.py`, `tests/eval/test_benchmark.py`, `scripts/render_local_benchmark.py` |
| Local startup and handoff | `scripts/demo-up.sh`, `demo-down.sh`, `_lib.sh`, `README.md`, `PROGRESS.md`, existing ADR 005 | `scripts/local-model-up.sh`, `local-model-down.sh`, `tests/contract/test_local_llama.py` |

Use paths above relative to `backend/src/ops/` for application/domain/adapter/entrypoint modules, and relative to `backend/` for backend test paths. UI/config/scripts/docs paths are repository-relative. Proposed files do not exist yet; inline names are planning targets, not broken links.

## 7. Implementation tasks and gates

Every task starts with rereading its source and callers, writes the specified regression first, observes the expected failure, implements the smallest complete change, then records actual commands and outcomes. Do not rewrite passing tests to fit new output. At every task end inspect the diff and leave it uncommitted. All commands in this section are **future instructions, not executed results**; pytest failures/skip counts depend on the eventual environment.

### Task 1 — Make the numerical foundation safe

**Requirements:** R1, R3, R8. **Files:** `backend/src/ops/domain/slo.py`, `counters.py`; `backend/tests/unit/test_slo.py`, `test_counters.py`.

**Consumes:** Existing `evaluate_metrics(...)`, `evaluate_72h(...)`, configured windows and coverage policy. **Produces:** Same public results with honest unknown/invalid/insufficient-data states.

- [ ] Add `test_missing_error_population_is_unknown`, asserting total=10 with a null or absent required error population yields unknown error rate/SLI/burn; an explicitly observed error count 0 remains healthy.
- [ ] Add `test_partial_long_window_never_fires_definitively`, asserting nine covered minutes cannot prove any 1h–3d tier; test each short/long coverage boundary and gap behavior.
- [ ] Add `test_invalid_histogram_never_emits_latency_page`, asserting nonmonotonic buckets and inconsistent +Inf/count invalidate affected windows and cannot produce supported page triggers. Preserve valid-window behavior rather than globally discarding unrelated valid evidence.
- [ ] Run `cd backend && uv run pytest tests/unit/test_slo.py tests/unit/test_counters.py -q`; observe the new assertions fail for the identified defects.
- [ ] Fix shared math once, inspect every caller and preview DTO; keep measured totals/gaps visible, never fabricate missing error zeros. Require fully valid configured coverage initially unless an explicit documented policy permits otherwise.
- [ ] Rerun the same tests plus `uv run pytest tests/unit/test_signals.py tests/unit/test_blast_severity.py -q`; require passing positive/negative cases. Review the local diff; do not commit.

### Task 2 — Protect effects, leases and durable budgets

**Requirements:** R4, R5, R11, R15, R16, R17. **Files:** The safe-work/budget paths in Section 6; existing saga/worker/guardrail tests.

**Consumes:** Existing `Transaction.read_control`, `write_control(expected_version)`, `renew_lease`, `CommandService.recheck`. **Produces:** `PersistentBudgetLedger(store, scope: str, limits: BudgetLimits, operational_clock: Clock, monotonic: Callable[[], float])`, with the existing reserve/record/remaining interface and atomic DB-backed counters.

- [ ] Add `test_guard_refusal_after_review_prevents_merge`: after approval, change a guard or expire approval; assert no CI/merge effect occurs, refusal is recorded and the saga follows its existing safe failure/hold path. Add a successful recheck counterpart.
- [ ] Add `test_one_executed_read_consumes_one_tool_slot` and a final-slot boundary test. Make validation check admission without consuming a second dispatch slot; the dispatcher owns one reservation immediately before the read. Repeated rejected/duplicate calls must not execute another read.
- [ ] Add budget tests for two workers racing for the last step, restart after reservation, unknown usage, repeated plans and 300-second operational expiry. Reserve requested output capacity before calls and settle known usage afterward; interrupted/unknown calls retain conservative reservation. Persist under versioned `agent_budget:<run_id>` control keys, with reservation IDs; do not release capacity merely because a worker disappeared.
- [ ] Add `test_lease_is_renewed_during_slow_model_call` and `test_lost_lease_discards_late_proposal_and_prevents_effect`. Renew a 30-second lease every 10 operational seconds while handling work, in separate short transactions. Lost renewal/DB access fails closed; cancellation is best-effort and late results are discarded.
- [ ] Cover lease loss during an already in-flight external operation: do not claim cancellation undid it. Record an uncertain outcome, inspect its receipt on recovery, and reuse the stable effect key rather than dispatch a second effect blindly.
- [ ] Run the new focused tests and observe failures. Implement through existing typed ports; keep domain budget arithmetic pure. Existing control CAS may avoid a schema change; any required migration needs coordinator review and a new numbered migration.
- [ ] Run worker/saga/budget tests, then repeat concurrency and restart checks against a disposable PostgreSQL database. Preserve `test_same_key_on_two_incidents_is_two_effects_never_a_borrowed_receipt`. Review diff; no commit.

### Task 3 — Add an explicit local Smol profile

**Requirements:** R2, R9, R13, R15, R16. **Files:** Composition/LLM adapter/config/example env plus new `backend/tests/unit/test_local_reasoning.py`.

**Consumes:** Existing `Reasoning` port and `LlmSettings`. **Produces:** `reasoning_profile` selection; `LlmSettings.max_concurrent: int = 2` and a local override of 1, validated >=1; preserved hosted defaults.

- [ ] Add tests asserting `local_smol` uses alias `smollm-local`, loopback URL, one slot and no hosted chain even with all remote fallback variables populated; unknown profiles and non-loopback URLs fail before inference.
- [ ] Assert rules/fault selection and `CHABAGAN_REASONING=rules` still behave as before; absent local model produces labelled unavailable/rules/manual review, never remote recovery or false AI success.
- [ ] Run `uv run pytest tests/unit/test_local_reasoning.py tests/unit/test_reasoning_adapters.py -q`, observe new failures, then implement profile construction and configuration validation.
- [ ] Acquire/pin a compatible llama.cpp binary and model only after execution is authorized; record version/hash/license, check flags and `/v1/models`, then start on 8081. Do not use port 8080 or expose the model externally.
- [ ] Add opt-in `tests/contract/test_local_llama.py`: actual response, requested/resolved alias, English structured output and cancellation. Skip with a precise recovery instruction when prerequisites are absent; a mock HTTP test is not a live gate.
- [ ] Rerun focused tests, inspect raw sanitized output and metadata, review diff; no commit. Do not change the hosted default until the local smoke passes.

### Task 4 — Constrain the exact visible decision space

**Requirements:** R2, R10, R16. **Files:** New `llm/schema.py`, existing adapter; guardrail/adapter tests.

**Consumes:** Canonical `provider_schema(role)` and compact role context. **Produces:** `constrained_schema(role, context)` without mutating the shared canonical schema.

- [ ] Write tests asserting per-request candidate enums equal visible aliases; evidence enums exclude foreign and omitted records; a second run cannot inherit the first run's enums. Assert canonical `STEP_SCHEMA` remains unchanged after both calls.
- [ ] Cover no candidates/no evidence, nullable claim IDs, injection aliases, empty arrays and triage tool enums. No candidates permits review only; zero evidence permits no generated citations. Keep semantic uniqueness/cross-field validation in Python because supported decoder schema features are limited.
- [ ] Run focused tests and observe failures. Implement a deep-copy specialization and connect it only to explicit local profile requests. Tell the model the expected fields as well as passing the decoder schema.
- [ ] Run the existing fault adapter and output guard tests unchanged. Deliberate fault outputs must still be rejected by production validation, even though a constrained generator would not normally emit them.
- [ ] In the opt-in live contract, use a tiny enum schema and inspect completed output; test token-limit truncation and unsupported schema behavior. Never silently fall back to unconstrained text while reporting constrained mode.
- [ ] Record actual runtime/schema version, constraints used, failures and diff; no commit.

### Task 5 — Compact evidence without concealing uncertainty

**Requirements:** R2, R9, R10, R14–R16. **Files:** New `llm/context.py`, `system_local_v1.md`; existing adapter; `backend/tests/unit/test_local_context.py`.

**Consumes:** Existing canonical context from `domain.attribution.build_context(...)`. **Produces:** `compact_context(...)` plus `context_limits` with original/visible counts and truncation/omission reasons; original storage is unchanged.

- [ ] Write tests asserting exact field diffs, effective times, contradictory evidence, nulls, `signed: false`, source gaps, structural corrections and `<untrusted>` separation survive compaction.
- [ ] Assert a decisive omitted record causes disclosed incompleteness and a bounded read/review path; it cannot create apparent full evidence or revive a vetoed candidate. Cover long log lines, Unicode evidence text, similar service names and empty evidence.
- [ ] Add ordering-invariance tests: permute evidence/candidate input, rename identifiers and shift all source times consistently; the grounded admissibility outcome must not depend on case names or list order. Keep ranking scores hidden from model prompts.
- [ ] Observe focused test failures, implement deterministic field selection and the versioned short English prompt, then use actual llama.cpp tokenization at the adapter boundary to enforce total input+schema+output capacity. If required facts do not fit, request review instead of blind truncation.
- [ ] Run context, guardrail, attribution and reseed tests. In a future real-model smoke, show a changed candidate ranking or model abstention versus rules with its exact evidence; a template narrative alone does not pass.
- [ ] Record prompt/schema digests, context omissions, actual token usage and diff; no commit.

### Task 6 — Add optional pretrained Laya triage

**Requirements:** R9, R15, R16. **Files:** Proposed Laya/hybrid files; composition; optional dependency group and lock; `backend/tests/unit/test_laya_reasoning.py`.

**Consumes:** Existing triage context and read-tool contract. **Produces:** `LayaTriage` and `HybridReasoning`, both conforming to `Reasoning.step(context) -> str`; hybrid declares the existing triage/attributor/verifier roles.

- [ ] With a clearly labelled scripted test double, assert Laya receives only bounded routing facts and fixed semantic choices. It cannot return arbitrary tool arguments, execute writes, approve, set autonomy or close.
- [ ] Assert chosen `trace` resolves to an actual known trace ID; chosen `revision` resolves an actual candidate/change; absent required records produces review/local-Smol fallback. `ready` ends triage only, not the incident. Repeated reads remain bounded by the existing loop.
- [ ] Implement/test `build_read_options(case)` at the existing application boundary and pass its map in triage context. Assert every available tool's arguments are derived from full case records/window, unavailable reads are omitted, and the Laya adapter never invents arguments from prose.
- [ ] Assert lazy import works without Laya installed; classic English checkpoint is explicit; Laya failure is audited and falls back only to local Smol triage. Cancellation reaches the active child and late output is discarded. Copy the child's actual metadata per step; do not invent token counts for encoder inference.
- [ ] Observe failures; implement the two small adapters and optional dependency pin. Keep ML libraries out of domain/application imports.
- [ ] Run mocked routing/loop tests; later run opt-in real Laya tests on enough attributable and missing-evidence cases to compare with no-Laya routing. Keep the feature disabled if it adds no measured benefit or breaks the locked environment.
- [ ] Review dependencies, actual latency/memory, trajectory and diff; no commit. This task is outside the pilot critical path when installation/quality is blocked.

### Task 7 — Expose honest model status and preserve operator workflow

**Requirements:** R6, R13–R17. **Files:** Insights/platform/API types and existing frontend pages listed in Section 6; API tests.

**Consumes:** Existing endpoints and actual adapter metadata. **Produces:** Additive `/agent/config` fields `profile`, `execution_location`, `components`, `constraints`, `fallback_policy`; existing fields remain compatible.

- [ ] Add API tests asserting key-free component metadata, local execution location, constraints requested versus actually verified, unavailable models and rules fallback labels. Read endpoints must not accidentally download/load heavy models.
- [ ] Keep `GET /platform/status` API readiness distinct from model availability. A stopped model degrades reasoning without removing healthy APIs or hiding prior incident history.
- [ ] Update existing UI to show Local/Hosted/Rules and active role/component, model identity, context omissions, constraint status, actual call counts and unknown usage. Do not use configured keys/model names as proof that inference succeeded.
- [ ] Preserve confirmation, correction, plan, approval, execute, verification, takeover, kill and closure controls; actual endpoints remain authoritative. No new mock responses or illustrative charts in product outcome pages.
- [ ] Run API tests, frontend `npm run typecheck` and `npm run build`; later inspect desktop and 360px layouts, keyboard focus, stale/error states and a complete real workflow through the LB.
- [ ] Record evidence and diff; no commit. The new fields are additive DTO changes and must be announced before implementation.

### Task 8 — Complete guarded remediation and relevant recovery proof

**Requirements:** R4–R6, R11, R12. **Files:** Existing command/executor/saga/verification modules and tests; shared verification DTO only if necessary.

**Consumes:** Human-confirmed cause, exact approved plan, post-action telemetry and operational/replay clocks. **Produces:** Same verification contract with explicit relevant dimensions and coverage; no model-generated success.

- [ ] Add tests where availability recovers but relevant latency or merchant/route impact persists: `symptom_resolved` must remain false/unknown and closure must refuse.
- [ ] Add insufficient-coverage and controller-interval tests; hold must cover the configured interval plus margin. Missing data resets or suspends proof according to explicit policy; it cannot count as healthy hold time.
- [ ] Assert desired/live/synced cause proof and symptom proof remain independent; scenario M cannot close from a successful Git sync. Preserve simulated provenance for plant-generated samples.
- [ ] Run failing tests, reuse the SLO evaluator for relevant post-action windows, then rerun positive recovery, failed recovery, approval rejection/expiry, stale target, worker crash and compensation tests.
- [ ] Exercise the real-local-Git path with simulated PR/CI/controller labels. Verify a changed/held guard blocks merge and a later emergency field is preserved. Human SRE closure occurs only after valid proof.
- [ ] Record raw windows, guard outcomes, receipts, event IDs and diff; no commit.

### Task 9 — Close live-path and architecture gaps

**Requirements:** R7–R10, R13, R17. **Files:** Existing typed run loader, observation composition, live telemetry adapter and contract/integration tests.

**Consumes:** Existing `LoadedDataset`, `DatasetLoader`, `LiveTelemetry.load(...)` and query ports. **Produces:** A typed load path accepted by `RunService.start` for live mode, with actual scope/provenance; application never imports concrete adapters.

- [ ] Add tests that `source=live` loads real query-port results, retains gaps/source identity, persists the run transaction and fails closed when essential metrics are unavailable. Do not simply delete the current rejection and call fixture data live.
- [ ] Move concrete observation assembly into entrypoints/composition; preserve pure application/domain boundaries and remove the architecture exception only after it becomes stale and its replacement test passes.
- [ ] Extend live contracts for all required latency buckets, merchant/route populations and reset/gap semantics; compare the same logical replay window with fixture results and disclose sampling differences.
- [ ] Demonstrate real Collector OTLP plus Prometheus receiver and all three backends. Test outage, trace-join gaps and bounded re-run queries. Context/change sources that remain fixture-derived must stay explicitly hybrid-labelled.
- [ ] Verify two independent APIs and active readiness checks, separate worker, shared DB state and one-effect replay across API failure. Keep model/Collector outages separate from DB readiness.
- [ ] Record executed integration/chaos commands, source query results and limitations; no commit. A fixture checker or a green static import test is not this live gate.

### Task 10 — Build a fair, reproducible benchmark and real report

**Requirements:** R14–R16 and evaluation honesty. **Files:** Proposed benchmark entry point/tests/render script, current calibration/eval paths; no runtime imports of labels.

**Consumes:** Preserved raw labelled synthetic inputs, versioned config, validated per-case outcomes and actual model metadata. **Produces:** Paired run manifest, per-case JSONL, summary JSON and separate measured charts under `artifacts/evidence/benchmark-<UTC>/`.

- [ ] Add `benchmark.main(argv)` with explicit choices `rules`, `local_smol`, `local_hybrid`, `gemini`; require `--allow-model-calls` and `--allow-remote` for Gemini. Default validates configuration/inputs without inference. Benchmarks cannot execute remediation or open incidents in the demo DB.
- [ ] Add tests asserting failures/timeouts remain in all-case denominators, retries are counted, rule fallback is separately classified, seeds/case identities never enter runtime logic and training/eval families cannot overlap.
- [ ] Fix `outcome_from` so identifier resolution and semantic support are distinct. Unknown semantic support is null/not reviewed, never `True` because an ID exists. Exact candidate/field matching and approved abstention labels determine task correctness; evidence semantic review is a separate blinded rubric.
- [ ] Add model-identity tests: a request for 3.5 resolving to 3.6 fails the genuine-3.5 comparison and cannot be labelled 3.5. Missing identity is unverified, not guessed from the model's own prose. Any successor comparison needs explicit selection and its own name.
- [ ] Implement Track A with identical compact context/candidates/validators and equivalent constrained output for both engines. Use matched loop scope to compare engines. Implement Track B separately for each actual end-to-end workflow; include Laya and extra critic/tool/retry work.
- [ ] Add reports for rules-only, unconstrained Smol, constrained Smol, Laya hybrid and verified Gemini. Warm-up, cold-start, caching and model loading are separately timed. Randomize paired order, retain raw timings and report family-aware uncertainty.
- [ ] Later run a small paired pilot only after all relevant safety/data gates pass and model/remote use is authorized. The planned larger study has 360 incidents; no such dataset or samples exist yet. Public fixture coverage and independent held-out-family evaluation are separate reports.
- [ ] Render measured charts only from the measured summary/JSONL with a verified sample count. Preserve the existing illustrative dashboard and its labels in a distinct presentation directory. Never overwrite it with an asserted measurement or a Gemini endorsement.

Proposed future CLI contract, to be implemented/tested before use:

```bash
cd backend
uv run python tests/eval/benchmark.py --variants rules,local_smol --allow-model-calls
uv run python tests/eval/benchmark.py --variants local_smol,gemini --allow-model-calls --allow-remote
```

No command above has been executed. Actual API calls, generated reports and hardware timing require later authorization; this planning task grants none.

### Task 11 — Package a reversible local startup

**Requirements:** R7, R13, R17 and delivery. **Files:** Proposed model startup/shutdown scripts; existing native stack scripts, README and binary provenance docs.

**Consumes:** Existing `_lib.sh` PID helpers, pinned model/runtime, validated local profile. **Produces:** `scripts/local-model-up.sh` and `local-model-down.sh`; opt-in integration from demo startup, no hidden downloads.

- [ ] Add a shell smoke using a harmless fake executable that asserts startup uses only the configured 8081/loopback/alias/model file and refuses absent files with an exact setup step.
- [ ] Assert repeated startup does not duplicate a managed process, shutdown stops only its recorded child process, and an occupied unrelated port is reported rather than killed. Preserve existing demo service/data state.
- [ ] Use existing PID/log helpers and model hash checks. Set `START_LOCAL_MODEL=1` as the explicit startup switch; otherwise leave current startup unchanged. A missing model degrades reasoning/status without silently resetting data or enabling remote fallback.
- [ ] Update README with setup/download provenance, offline-after-setup behavior, hardware assumptions, local-vs-in-tab distinction, scoped stop/reset and exact limitations. Do not add a second supervisor/framework.
- [ ] Later perform a fresh-checkout startup and shutdown rehearsal on the target host, record versions/ports/readiness, inspect logs for secrets and preserve evidence. No commit or push.

### Task 12 — Run the final readiness gate and hand off

**Requirements:** R1–R17, full scenario/variant coverage, documentation. **Files:** Existing tests/evidence ledger, README/PROGRESS and ADR/C4 documents; this plan's checkboxes.

- [ ] Use the `verify` skill during authorized execution to discover the final project's checks; run formatter check/lint, relevant domain/architecture/API/acceptance/replay tests and frontend typecheck/build.
- [ ] Run actual disposable-PostgreSQL integration and stack chaos tests; inspect skips as blocked coverage, not passing behavior. Run genuine local Smol/Laya smoke separately because ordinary pytest forces rules and disables dotenv.
- [ ] Exercise corrected A human-confirmed recovery, B exclusions, F/G holds, M persistent symptoms, P abstention, Q injection and R model faults; complete A–R/ten-variant coverage, reseeding/renaming and all required guard boundaries before claiming full readiness.
- [ ] Demonstrate a model materially affecting ranking/review and tool-result reflection, plus correction persistence/reuse, kill during a call, worker recovery and API failover. Record measured versus simulated versus scripted proofs explicitly.
- [ ] Update the living docs to current paths/commands; preserve historical reports. Existing ADR 005 is now `docs/adr/005-runtime-model-guardrails.md`, not the earlier `005-model-guardrails.md` path.
- [ ] Review every local diff and artifact, disclose remaining failures/blockers and actual executed commands with exit codes, identify the next dependency and stop at freeze. Leave all work uncommitted and unpushed.

## 8. Benchmark measurement contract

| Question | Metric and denominator | Required interpretation |
| :--- | :--- | :--- |
| How accurate? | Correct supported attribution or required abstention / all scored cases, including errors | Separate attribution accuracy, precision, false abstention, healthy-input false incidents and unlabelled cases |
| Are citations trustworthy? | Resolvable citations / citations; independently supported claims / reviewed claims | Resolution is not semantic correctness; unknown review remains unknown |
| How fast? | End-to-end p50/p95 to validated machine outcome; model-only time separately | Include routing, reads, constraint processing, retries and validation; exclude human waiting but report it separately |
| How much faster? | Sum of paired comparator durations / sum of paired local durations | Use identical cases and record failures; do not divide unrelated medians or cherry-pick successful cases |
| Less computation? | Per-component CPU-seconds, local RAM/GPU memory/energy and actual calls/tokens | Token/call reduction is a workload proxy; no hosted Gemini FLOP/energy ratio is observable from client timing |
| Reliable under failure? | Validated completion / all requests; refused attempts and actual effects | Shared backend guards protect both baselines; do not give Gemini weaker safeguards |
| Is Laya worthwhile? | Hybrid minus no-Laya paired quality/latency/resources | Drop or disable the router if it adds overhead without sufficient benefit |

Store requested/resolved model ID, runtime/backend version, model hash, prompt/schema digest, input byte/hash and case-family identity, visible evidence scope, settings/caching, per-step role/component, all call attempts, usage with nulls, tool/validation durations, error/finish reason and final validated outcome. Store sanitized responses and evidence links; never keys or private chain-of-thought. Keep scenario labels in evaluation metadata only.

For Gemini, distinguish prompt, generated, cached and available thinking tokens. Different tokenizers prevent equal-token compute assumptions; compare common evidence characters/records alongside native counts. Model-reported confidence is not calibrated probability. Give family-level paired intervals; zero observed unsafe effects is a finite-suite observation, not a guarantee.

**Comparator identity caveat:** Google's documentation checked during this conversation says `gemini-3.5-flash` requests redirect to `gemini-3.6-flash`. Genuine 3.5 benchmarking is unavailable unless the chosen provider can establish actual 3.5 identity. Do not silently substitute, label a successor as 3.5, or fabricate a verdict “given by Gemini.” A later Gemini-authored assessment, if explicitly authorized, must be saved verbatim with model identity/time/input digest and labelled an opinion, separate from deterministic scoring.

## 9. Requirements and acceptance crosswalk

| Requirement | Preserve / complete | Primary tasks |
| :--- | :--- | :--- |
| R1 | Correct exclusions, independent SLI paths, configurable objective/budget/windows | 1, 7, 12 |
| R2 | Exact grounded attribution, substantive model role, human confirmation/decline | 3–5, 7, 10, 12 |
| R3 | Graph-based impact, user/internal split, severity | 1, 12 |
| R4 | Valid least-invasive ladder and eight code guards | 2, 8, 12 |
| R5 | Shared idempotency, audit, receipt inspection and safe replay | 2, 8, 12 |
| R6 | Complete workflow, failure escalation, durable history, human closure | 7, 8, 12 |
| R7 | Real Collector, both receivers, three backends and actual fault tests | 9, 11, 12 |
| R8 | 72h coverage/reset/gap/latency/merchant/route and budgeting semantics | 1, 8, 9, 12 |
| R9 | Bounded real query evidence, joins, missing sources and honest live boundaries | 5, 6, 9, 12 |
| R10 | Mechanism-ranked exact-field multi-source candidates; alternatives | 4–6, 10, 12 |
| R11 | Human-reviewed field-level Git saga, sync/ownership checks and compensation | 2, 8, 12 |
| R12 | Separate cause/symptom/hold, all relevant SLIs and sufficient coverage | 8, 12 |
| R13 | Actual role/model telemetry, independent watchdog and degraded state | 2, 7, 9, 11, 12 |
| R14 | Honest calibration, supporting evidence, persistent correction reuse and PIR | 5, 7, 10, 12 |
| R15 | Bounded real model/tool/result/reflection loop, checkpoints and durable budgets | 2–7, 12 |
| R16 | Code input/tool/output/policy/budget layers and real fault adapter | 2–6, 10, 12 |
| R17 | Two independent APIs, active LB, shared DB, separate recoverable worker | 2, 9, 11, 12 |

One unresolved source discrepancy from the earlier scan is the local “metric plus trace or log” attribution gate versus Part I's stronger metric-and-trace wording. Read the full authoritative sections and record the interpretation/organizer clarification before declaring complete R2 coverage. Do not fabricate a trace or silently weaken the official evidence condition.

## 10. Verification commands — future use only

These existing command names/paths were checked against source, not executed in this planning turn. Proposed test files become runnable only after their owning task creates them. Model commands below perform inference and therefore require later authorization. DB tests truncate tables: use a disposable test database, never the demo database.

```bash
# Backend checks, from backend/
uv run ruff check .
uv run ruff format --check .
uv run pytest tests/unit tests/architecture tests/api tests/acceptance tests/replay -q

# Real PostgreSQL tests, after setting DATABASE_URL to a disposable database
uv run pytest tests/integration -q

# Actual stack failures, after explicitly starting the disposable demo stack
CHAOS_STACK=1 uv run pytest tests/chaos -q

# Actual model smoke and bounded loop, after local model setup
uv run python -m ops.entrypoints.cli llm-smoke --adapter llm
uv run python -m ops.entrypoints.cli attribute corrected/A --adapter llm --loop --brief
uv run python -m ops.entrypoints.cli attribute advanced/P --adapter llm --loop --brief
uv run python -m ops.entrypoints.cli attribute advanced/Q --adapter llm --loop --brief
uv run python -m ops.entrypoints.cli fault-drill

# Frontend checks, from frontend/
npm run typecheck
npm run build
```

Evidence for the full workflow must also include real endpoint/browser interaction. A CLI attribution command does not prove approval, execution, recovery and closure. Tests using scripted models or an in-memory store remain useful but must retain those labels.

## 11. Time, hardware and decision gates

### Two-hour pilot, after safety prerequisites

| Time | Scope | Stop condition |
| :--- | :--- | :--- |
| 0–20 min | Confirm freeze/permissions/prerequisites; pin local runtime/model and establish a real constrained response | Missing binary/model or schema incompatibility is a blocker, not grounds to fake output |
| 20–55 min | Local-only profile, visible-ID constraints and compact context through existing guards | No remote fallthrough; no lost decisive evidence |
| 55–85 min | Existing bounded loop and operator workflow smoke; use Laya only if already working | Preserve tool/reflection behavior and honest fallback |
| 85–110 min | Supported case, missing evidence, injection, kill and failure checks | Any unsafe effect or arithmetic regression blocks demo readiness |
| 110–120 min | Inspect outputs, record actual gaps and rehearse | Report pilot status; do not claim full R1–R17 verification |

Full local integration was estimated in conversation at 4–7 focused engineer-days, with additional work for a credible comparative study. Current safety/live gaps can extend that. These are planning ranges, not measured delivery times, and no training is part of the initial scope.

Earlier alternatives remain out of scope: a fully browser-only read-only analyzer was estimated at 2–4 weeks, and a broad browser-only replacement at 4–8+ weeks with mandatory architecture conflicts. They are different products, not hidden deliverables of this native-local plan. If 360M fails the quality gate, first preserve review/fallback and the existing valid baseline; evaluating a larger Smol or subsequent fine-tuning needs a separate authorized experiment. Do not assume English-only training removes parameters or that reducing context removes model weights.

### Hardware planning, not measured sizing

Reuse a suitable modern Core i5/Ryzen 5 machine with SSD and 16 GB RAM where available; budget 32 GB for comfortable co-location of both models and the full telemetry/database stack. CPU-only inference is supported in principle, but no reviewed hardware purchase guarantees the illustrative 0.60 s mean. Benchmark before buying a dedicated GPU.

| Scenario | Conversation planning budget, BDT | Boundary |
| :--- | ---: | :--- |
| Existing compatible machine | 0 additional | Assumes sufficient free resources; not every user's Chrome device qualifies |
| New CPU-only 16 GB + SSD machine | 70,000–85,000 | Estimate, excluding monitor/UPS/electricity |
| More comfortable 32 GB full-stack machine | 90,000–120,000 | Estimate, not a supplier quote or throughput guarantee |

A retailer reference checked during this conversation listed a Ryzen 5 8500G desktop with 8 GB RAM/512 GB SSD at ৳58,999 before memory upgrade. Recheck real prices and configuration before procurement. Smol's approximately 386 MB Q8_0 artifact excludes model runtime, KV cache, Laya, OS, DB and telemetry memory. Laya's classic English model is itself substantial; do not advertise the entire application as a sub-500 MB package.

## 12. Presentation dashboard — retained, not benchmark evidence

![Illustrative comparison charts. Not measured results; no Gemini verdict obtained.](artifacts/reports/localapproach/comparison.png)

[Scalable chart source](artifacts/reports/localapproach/comparison.svg).

| Preserved chart assumption | Value |
| :--- | :--- |
| Local overall accuracy | 93.86% |
| Local exact attribution / correct abstention / supported evidence | 95.0% / 95.0% / 97.0% |
| Gemini comparison accuracy / attribution / abstention / evidence | 95.8% / 95.6% / 97.0% / 98.0% |
| Local mean / p95 | 0.60 s / 1.40 s |
| Gemini comparison mean / p95 | 2.40 s / 4.80 s |
| Illustrative mean speedup | 4.0× |
| Generative input-volume proxy | 1,500 local / 4,500 comparator reference-token units |
| Illustrative generative calls | 1 local / 3 comparator; excludes Laya encoder work |
| Actual comparative samples collected | 0 |
| Real Gemini-authored verdict | Not obtained |

These constructed values are not measured observations, calibrated predictions or independent accuracy counts. There is no underlying scored dataset from which 93.86% was calculated. The one-call illustration is not the default bounded-loop call count described above. Total compute reduction is unknown. Preserve the visible illustrative labels; future measured plots must live in an evidence directory with real denominators and provenance.

## 13. Recovery, rollback and acceptance

- If Smol is unavailable or fails schema/evidence validation: preserve raw input and rejected output, stop within budget, show labelled rules/manual review and retain prior incident state. No hosted fallback in local mode.
- If Laya is missing, slow or inaccurate: use `local_smol`, keep its unavailable/disabled status explicit and preserve the existing tool loop. It is not a safety authority.
- If a compact packet cannot represent enough evidence: perform a bounded actual read or ask one targeted human question; never truncate into certainty.
- If a lease or durable budget cannot be read/renewed: cancel/ignore late reasoning, record degradation when storage returns and do not dispatch an unowned effect. Inspect receipts on recovery.
- If a model alias changes: fail the intended comparator identity gate and preserve the actual metadata. Do not relabel existing results.
- If any quality or safety gate regresses: preserve the existing valid adapter/config and use scoped local changes to revert only this feature. No reset, force push, deleting prior evidence or overwriting another contributor's changes.
- Full acceptance requires the applicable gates and R1–R17 coverage above, real local model evidence, actual infrastructure checks, human closure, explicit limitations and a cleanly described local diff. It cannot be inferred from a good-looking chart.

## 14. Self-contained execution handoff

**First action on resumption:** Read this file and governing docs; inspect branch/status/HEAD and current source; confirm execution authorization and freeze. Current user authorization remains documentation only. Do not begin with a model download, deployment or full pytest run.

**Order:** Task 1 → Task 2 → Tasks 3–5 → Task 7 → Task 8 → Task 9 → Task 11 → Task 12. Task 6 is optional after the Smol path works. Task 10 measurement depends on corrected math, stable model integration and explicit authorization for any model/remote calls.

**Task completion record:** Requirement IDs; files changed; exact commands and exit statuses; evidence path; actual adapter/model/runtime identity; real/scripted/simulated distinction; known gaps; next dependency. Use reviewed local diffs instead of commits. Never mark unchecked tasks complete because another document says VERIFIED.

**Remaining authority decisions:** Team-leader rulebook/development-method and freeze confirmation; coordinator approval of any schema/migration/DTO change; later user authorization to implement or run models/benchmarks; explicit comparator selection if genuine Gemini 3.5 cannot be served. Routine implementation choices already specified here do not need repeated permission questions.

**Current deliverable:** This plan and the existing illustrative PNG/SVG only. No application source/config changed by this planning task; no training, model calls, services or benchmark runs; no commit/push.

## 15. Sources and reading order

1. [AGENTS.md](AGENTS.md), [MASTER_PROMPT.md](MASTER_PROMPT.md), [source hierarchy](docs/00-SOURCE-OF-TRUTH.md), [architecture](docs/02-ARCHITECTURE.md), [shared contracts](docs/03-DATA-API-CONTRACTS.md), [plan of record](plan.md).
2. [Scenario matrix](docs/06-TEST-AND-SCENARIO-MATRIX.md), [R14](docs/requirements/R14.md), [R15](docs/requirements/R15.md), [R16](docs/requirements/R16.md), [R17](docs/requirements/R17.md), and the other requirement specs for each task.
3. [Durable-store ADR](docs/adr/003-event-store-outbox-idempotency.md), [GitOps ADR](docs/adr/004-gitops-safe-remediation.md), [current guardrail ADR](docs/adr/005-runtime-model-guardrails.md), [C4 containers](docs/c4/container.md).
4. [llama.cpp server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server) and [grammar/schema support and limitations](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md): native local API, constrained decoding, cancellation/runtime flags to verify against the acquired release.
5. [Smol GGUF artifact](https://huggingface.co/HuggingFaceTB/SmolLM2-360M-Instruct-GGUF) and [SmolLM2 model card](https://huggingface.co/HuggingFaceTB/SmolLM2-360M-Instruct): pretrained English-oriented model, license, deployment and limitations.
6. [Laya English checkpoint](https://huggingface.co/convaiinnovations/laya), [checkpoint configuration](https://huggingface.co/convaiinnovations/laya/blob/main/rl_agent_config.json), [known limits](https://github.com/NandhaKishorM/laya/blob/main/docs/benchmarks.md): typed decisions, classic versus Vega distinction and task-specific evaluation needs. [Quantization investigation](https://github.com/NandhaKishorM/laya/issues/790) explains why a smaller export cannot be assumed behaviorally equivalent; native initial integration avoids that conversion.
7. [Google model transition notice](https://aistudio.google.com/docs/whats-new-gemini-3.5), [Gemini response/usage metadata](https://aistudio.google.com/api-reference/generate-content): resolve real identity and record native usage rather than infer hosted compute.
8. [Hardware reference](https://www.startech.com.bd/desktops?page=2): conversation-time retail example only; refresh before buying.

External sources were researched earlier in this conversation; APIs, artifacts and prices can change. Reconfirm them during an authorized setup without changing the recorded provenance of any historical run.
