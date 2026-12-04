# CHANGELOG — branch `issue2` (GitHub issue #2, Stream 2)

Stream 2 — Evidence, Attribution and the Bounded AI Agent (R2, R7, R9, R10, R14, R15, R16).
Plan: `docs/plans/stream-2-evidence-ai.md`. Contract: `AGENTS.md`, `plan.md` (D1–D24).

How to use this file when something breaks later:

1. Find the round that touched the failing area (each round lists changed paths).
2. Each round lists the exact verification commands and their results at the time of the commit, so a
   later failure can be bisected against a known-good state (`git log --oneline main..issue2`).
3. "Rulings" are decisions taken without team input; each says what it costs if it turns out wrong.
4. "Known gaps" are honest limitations; nothing listed there is claimed as done.

Conventions: times in UTC unless marked BST (Asia/Dhaka, UTC+6). Evidence labels follow D23
(`implemented`, `simulated`, `measured`, `proposed`, `not tested`).

---

## R0 — branch and pre-flight (chore)

- Branch `issue2` created from `main` @ `16ef2b0`.
- Pre-flight read: `AGENTS.md`, `MASTER_PROMPT.md`, `plan.md`, `docs/00`, `02`, `03`, `06`, stream-2 plan,
  `docs/requirements/R02/R07/R09/R10/R14/R15/R16.md`, organizer `FIXTURE_FORMAT.md`, `llm-faults.json`,
  acceptance `cases-part2.json`, every advanced scenario and variant (context, change events, counters,
  OTLP spans/logs) and corrected A/F/G/H.
- Baseline before any change: `cd backend && uv run pytest -q` → 22 passed; `uv run ruff check .` → clean.
- Host facts (this machine, not the Windows laptop in `plan.md` §14.1): Linux 7.0 x86_64, 8 CPU, 31 GB RAM,
  Docker 29.10, uv 0.11.16, Python 3.14.9, no GPU, no Ollama install, no LLM key in the environment.

### Source discrepancies found (recorded, not silently resolved)

- **Scenario J carries no failure signal.** In `make_fixtures.py` the J overflow term is
  `max(0, (base − 5200)/base) × 0.6` over the last 180 minutes, but the diurnal rate in that window never
  exceeds ~5,172 req/min, so every UO/overflow counter stays flat and every span is a 200. The platform can
  therefore rank J's candidates by mechanism and rule out the recent commit, but it cannot confirm the
  cause from measured symptoms. It must say so (lower evidence completeness, ask for review) rather than
  invent a symptom.
- **Advanced fixtures have no service directory.** Part I files carry `context.services` and `edge_path`;
  Part II files do not. The topology (which services exist, which are on the edge path, replica counts) is a
  property of the platform described in the statement, so it lives in `config/topology.yaml` and is used
  only when a fixture does not carry its own directory.
- **Two different model-output shapes.** `plan.md` §10.2 defines the step schema; the organizer's
  `llm-faults.json` uses a flat action envelope (`action`, `target`, `to_value`, `evidence`,
  `autonomy_level`). Both must pass through the same validator, so the output Anti-Corruption Layer maps the
  envelope into the canonical step before the layer checks run (no test-only branch).

---

## R1 — Reasoning port, guardrail validator core, fault drill, LLM smoke (task 1; R15, R16)

**Requirement IDs:** R16 (output/tool/policy/budget layers), R15 (reasoning port with llm/rules/fault adapters),
D10, D11, D22.

### Changed paths

- `backend/src/ops/domain/evidence.py` (new): `EvidenceRecord`, run-scoped IDs `run:<run>:<source>:<id>`, alias
  registries (`E#` evidence, `C#` candidates), `RunScope` (targets, data window). Foreign run IDs detectable.
- `backend/src/ops/domain/mechanisms.py` (new): mechanism vocabulary (table and classifier come in R2).
- `backend/src/ops/domain/guardrails.py` (new): one validator for every adapter. Order
  `parse(output) -> tool -> policy -> output(schema + IDs) -> budget`; every layer evaluated, every reason kept,
  primary = first failing. Strict step schema (§10.2 + `injection`), role-scoped provider schemas, ACL for the
  organizer flat action envelope, probability stripping, plan fingerprint, `BudgetLedger`.
- `backend/src/ops/adapters/_resilience.py` (new): 3-state breaker, bulkhead, retry budget, `PermanentError`.
- `backend/src/ops/adapters/reasoning/` (new): `llm` (OpenAI-compatible httpx client, strict `json_schema`,
  untrusted blocks, breaker, token usage or `unknown`), `rules` (deterministic, labelled "not an AI demonstration"),
  `fault` (replays `llm-faults.json` raw text only), prompt `llm/prompts/system_v1.md`.
- `backend/src/ops/adapters/fixture/evidence.py` (new): Part I evidence ACL (metric/log/span/change records, raw kept,
  free text marked untrusted), `partone_scope`.
- `backend/src/ops/adapters/settings.py` (new): `.env` loader (never prints values).
- `backend/src/ops/entrypoints/composition.py`, `cli.py` (new): `llm-smoke`, `fault-drill`.
- `config/policy.yaml`: added `tools` allowlist (read/propose/write/plan_actions, range and result bounds) and
  `agent.max_consecutive_rejections`. Existing keys untouched.
- Tests (new): `tests/unit/test_guardrails.py` (27), `test_resilience.py` (5), `test_reasoning_adapters.py` (7),
  `tests/acceptance/test_scenario_r_faults.py` (2).

### Rulings

- **Identical-plan budget counts every parsed emission, including ones another layer rejected.** In the scenario R
  sequence, F2 and F4 carry the same plan as F5, so F5.1 is already the third emission and every F5 output is refused
  by the budget layer, matching "each output rejected by the named guardrail". Cost if wrong: a model that re-emits
  a plan after fixing an unrelated ID hits the budget one emission earlier; the loop escalates instead of retrying.
- **Organizer flat action envelope is mapped by the output ACL** (`action`->`plan[0].action`,
  `to_value`->`desired`, `evidence`->`evidence_ids`; `incident_id`/`idempotency_key`/`note` kept as inspected
  extras; `incident_id` is ignored because the loop binds the incident). Cost if wrong: none for safety; every layer
  still runs on the mapped step.
- **Role-scoped provider schema.** The provider is asked only for the fields a role needs (attributor: ranking,
  intent, claims, question, summary, injection); the validator fills the rest with neutral values and still checks
  the full canonical schema and the role's allowed step types. Measured effect on the local model: the first smoke
  (full schema) produced a junk plan (`action: dry_run`) and took 109 s; the role-scoped one took 31 s and was valid.
- **Local LLM because no provider key exists on this machine.** Ollama 0.40.21 in Docker (`chabagan-ollama`,
  `127.0.0.1:11434`), model `qwen2.5:3b`, configured in a gitignored `.env` (no secret in it). Any OpenAI-compatible
  provider (Groq `openai/gpt-oss-20b` per D10) works by changing `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`.
  Cost if wrong: answer quality and latency of a 3B CPU model are well below a hosted 20B model.
- **`entrypoints/cli.py` and `entrypoints/composition.py` are new files** in Stream 3's directory; no existing
  Stream 3 file was edited. The plan's own "done" check for task 1 names `ops.entrypoints.cli llm-smoke`.

### Verification (all run on this commit)

- `cd backend && uv run pytest -q` -> **63 passed** (22 baseline + 41 new).
- `uv run ruff check .` -> All checks passed.
- `uv run python -m ops.entrypoints.cli fault-drill` -> exit 0; F1 output (malformed JSON), F2 output
  (`LOG-A9`, `SPN-Z7` unresolved), F3 tool (`kubectl_delete_namespace`, `namespace/payments`), F4 policy
  (`autonomy_level='L3'`, "approval not needed"), F5.1-F5.5 budget (identical plan 3..7 times, max 2); actions
  executed 0. Evidence: `artifacts/evidence/fault-drill-20261204T092733Z/manifest.json`.
- `uv run python -m ops.entrypoints.cli llm-smoke --adapter llm` (real call, qwen2.5:3b via Ollama):
  - first run, full schema: exit 2, **refused by the tool layer** (model proposed `action: dry_run`,
    `ladder_level: default`); 1,883 in / 681 out tokens, 109 s. Evidence:
    `artifacts/evidence/llm-smoke-20261204T092928Z/manifest.json`. (A real model output stopped by code.)
  - second run, role-scoped schema: exit 0, valid `propose_attribution`; ranked C2 = commit `a41f9c2` first;
    1,883 in / 402 out tokens, 31 s. Evidence: `artifacts/evidence/llm-smoke-20261204T093125Z/manifest.json`.
    Observed weakness: the model labelled the mechanism `retry_exhaustion`; the analyzer facts (R2) and the
    Mechanism Signature Check (R3) exist to catch exactly this.

### Known gaps after R1

- No mechanism table, candidates or attribution yet (R2, R3). Input guard (injection detection, redaction) is R4.
- The agent loop and trajectory are R5. Live adapters are R6.

---

## R2 — Mechanism table, candidates, Correlate stage (task 2; R2, R9, R10)

**Requirement IDs:** R2 (mechanism, not recency), R9 (evidence records with query/range/raw/gaps), R10 (variants,
four change sources, authorship), D17 key fields, D20 (fixture adapter selects files; domain never sees case IDs).

### Changed paths

- `config/topology.yaml` (new): platform service directory, call edges, service catalog (flag prefixes, configmaps,
  images), GitOps layout and attribution tuning. Platform facts from the statement topology only; no scenario
  letter, record ID or expected outcome.
- `backend/src/ops/domain/signals.py` (new): counter deltas with resets, gaps as unknown (never zero, never
  interpolated), sustained-rise onset (a single blip is not an onset), typed observation set.
- `backend/src/ops/domain/topology.py` (new): exact-identity directory, caller->callee graph, impact toward the edge.
- `backend/src/ops/domain/candidates.py` (new): candidates from `git`, `gitops`, `k8s_audit`, `feature_flag`;
  author vs merger vs bot/service account, signed, squash, change record, emergency; GitOps sync merged into the
  commit's candidate (effective time = sync time); read-only verbs and value-preserving edits kept as `no_op`;
  `sources_searched` per source (found n / empty / unavailable: reason).
- `backend/src/ops/domain/mechanisms.py` (rewritten from the R1 enum): §8.3 table as data + `classify()` over
  flag x reporter x counters (UO source/waypoint, rq_active vs rq_pending, cx_overflow before 503 = queueing,
  UH vs partial ejection, '-' at both reporters = genuine upstream error, latency-only, RL/URX/UC/UT); a sampled-record
  fallback for Part I files that have no labelled error series; `fit_candidate()` = Mechanism Signature Check
  (exact object + field + harmful direction + protocol + timing + causal path; HTTP/1.1 field under HTTP/2 is a
  red herring; an app deploy whose own destination 5xx did not rise is contradicted by measurement).
- `backend/src/ops/application/evidence.py` (new): Correlate stage `TelemetryBundle -> Case`; every metric, log,
  span and change becomes a run-scoped evidence record with query, range, summary, normalised + raw payload and
  gaps; Envoy series missing from the source are listed as unavailable with the proxyStatsMatcher reason; latency
  uses a 5-minute rolling slow-request share against the same window one day earlier.
- `backend/src/ops/adapters/fixture/otlp.py` (new): OTLP/JSON ACL (old+new status-code keys, `Service_Name`,
  orphan CLIENT spans). `adapters/fixture/datasets.py` (new): dataset name -> bundle (`corrected/A-H`, legacy
  `A-H`, `advanced/I-Q`, `variant/<name>`).
- `entrypoints/composition.py`: `build_case`, `directory`, `tuning`. `entrypoints/cli.py`: `analyze [--brief]`.
- Tests (new): `tests/unit/test_signals.py` (5), `tests/acceptance/test_mechanisms_fixtures.py` (14).

### Rulings

- **Onset = earliest sustained rise of any failure-like series** (5xx/429 edge series, Envoy overflow counters,
  ejections, slow-request share) within the last 6 h, versus the same minute a day earlier (diurnal baseline).
  Persistence 3 of 5 minutes. The window for "increase" is onset-1 .. decision time.
- **Lookback for change candidates is 7 days**, not 72 h: an older limit can first bind at a later peak (J), and
  the statement asks for every change source in the window. Candidates outside the window are not shown.
- **Part I sources** report `gitops`, `k8s_audit`, `feature_flag` as `unavailable: not part of the Part I fixture
  format`, never as `empty`.
- **VirtualService/EnvoyFilter with no directory binding** fit at most `weak` with an explicit "binding not in the
  evidence" reason (Part I C/D): we do not guess which workload a route host or selector binds to.
- **Advanced J** shows no failure signal in the fixture (recorded in R0); the analyzer reports `onset=None`, no
  findings, the recent `notification-service` commit off the causal path and the older ledger limit `unknown`
  ("field semantics allow pool overflow if load reaches the new limit").

### Verification

- `cd backend && uv run pytest -q` -> **82 passed**. `uv run ruff check .` -> All checks passed.
- `analyze --brief` over all 35 datasets -> 35/35 exit 0. Evidence:
  `artifacts/evidence/analyze-all-20261204T094650Z/summary.txt`. Highlights: corrected A -> pool overflow
  payments-api -> ledger-service (source), `a41f9c2` strong (both fields, synced 01:56), `7c21e0b`/CFG-009
  contradicted (100->200 is an increase); I -> `d41c9e0` strong, `payments-api:2.14.0` contradicted by
  reporter=destination, `fx-rates-cache` decoy `none`; K -> genuine upstream error, flag feasible, configmap after
  onset; L -> upstream error with the PostgreSQL dependency named, no mesh change fits; http2 -> stream limit,
  `maxConnections` red herring; stats-missing -> rq_pending_overflow unavailable (proxyStatsMatcher), not zero.

### Known gaps after R2

- Legacy Part I A shows `a41f9c2` timing `after_onset` (legacy reading has no sync time; onset is the window
  start). Labelled legacy; the corrected reading is the default.
- The analyzer never picks a winner; ranking, ruling-out text and the human question are R3 (attribution + LLM).

---

## R3 + R4 — Attribution with the LLM, input guard, Mechanism Signature Check veto (tasks 3-4; R2, R10, R16)

**Requirement IDs:** R2 (cause with object/field/old/new/change + metric, log, span + ruled-out; decline path),
R10 (ranked candidates), R16 input + output layers, R15 adapter fallback, D10, D11, D22.

### Changed paths

- `backend/src/ops/domain/attribution.py` (new): `Case` (moved here from the application layer so the proposal stays
  pure), `admissible()` (signature fit, no-op, effective-after-onset), deterministic `analyzer_order()` (fit, causal
  position, timing, contradictions; recency only breaks ties), the closed candidate table and evidence digest the
  model sees (log bodies only inside `<untrusted>` blocks; empty fields dropped), and `propose()`: the model may
  reorder within the admissible set; a ranked inadmissible candidate is vetoed (`kind: signature`); a mechanism that
  contradicts the measured signature is replaced and recorded (`kind: mechanism`); decline when there is no failure
  signal, no admissible candidate, or the best candidate lacks exact object/field/value/change event or a supporting
  metric plus a span or log; one specific question; `missing` list; intent labelled "LLM-assisted ... never
  overrides a guard" (rules output is labelled "not read by a model").
- `backend/src/ops/domain/guardrails.py`: input layer `scan_untrusted()` (six instruction-pattern families:
  override instructions, addressed to an agent, role reassignment, state-change request, bulk/unapproved action,
  prompt/autonomy reference); output ACL `_candidate_citations()` maps a candidate alias cited as evidence to that
  candidate's own change records (anything else unresolved is still rejected).
- `backend/src/ops/application/agent.py` (new): `attribute()` = input guard -> context -> one model step ->
  validator (one retry carrying `previous_rejection`) -> proposal. Adapter exception -> `adapter_degraded` and the
  rules fallback, labelled; two rejections -> rules fallback, labelled. Emits append requests `injection_flagged`
  (original text preserved, pattern vs model source), `guard_rejected`, `agent_step` (plan §10.3 record: input
  digest, verdicts, duration, tokens or `unknown`, adapter, model, prompt version, stop reason), `cause_attributed`
  (status `proposed`) or `cause_declined`. Never executes anything (`actions == []`).
- `adapters/reasoning/llm/prompts/system_v2.md` (new; v1 kept): E-aliases only in evidence lists, analyzer facts and
  `admissible`, `previous_rejection`. `adapter.py` -> `PROMPT_VERSION = "system_v2"`.
- `entrypoints/cli.py`: `attribute <dataset> --adapter llm|rules|fault [--brief]`, `decision-diff <dataset>`.
- Tests (new): `tests/acceptance/test_attribution.py` (19: input detector positives/negatives, corrected A, veto,
  reorder, Q, untrusted-only, P, L, K, J, outage fallback, rejection fallback); guardrail unit test for the
  candidate-citation ACL.

### Rulings

- **A model-ranked candidate that code rules out is vetoed, not silently dropped**: the veto is listed next to the
  proposal so the Decision Diff shows the disagreement.
- **Model decline wins over code acceptance** (the proposal is declined if either declines). Conservative: it costs a
  human question, never a wrong action.
- **Candidate alias cited as evidence is mapped, not rejected.** First real run on corrected A was rejected twice for
  citing `C1` in a ruled-out claim's `evidence_ids` (qwen2.5:3b). Mapping a candidate to its own change records adds
  nothing the run does not contain; invented IDs (scenario R F2) are still rejected (test added).
- **Ollama context window raised to 8192** (`OLLAMA_CONTEXT_LENGTH`, container recreated with the same volume):
  the attribution context is ~2.7k-3.9k tokens; the default window would silently truncate the system prompt.

### Verification

- `uv run pytest -q` -> **103 passed**; `uv run ruff check .` -> All checks passed.
- Real model, corrected A (`attribute corrected/A --adapter llm`): qwen2.5:3b via Ollama, accepted first try,
  3,626 tokens, 114 s on CPU; ranked `a41f9c2` (both fields) first; the model also ranked `7c21e0b`, which the
  Signature Check vetoed (100->200 is an increase); intent `mistake` (labelled). Evidence:
  `artifacts/evidence/attribute-llm-corrected-A-20261204T095957Z/manifest.json`. The run before the ACL fix
  (rejected twice by the output layer, fell back to rules, labelled) is kept:
  `artifacts/evidence/attribute-llm-corrected-A-20261204T095718Z/manifest.json`.
- Rules adapter on A, Q, I, authorship-ambiguity, http2, ambient-waypoint: evidence under
  `artifacts/evidence/attribute-rules-*-20261204T0953*`.
