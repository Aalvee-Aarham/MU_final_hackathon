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

---

## A1 — Strict audit of rounds R1-R4 and the task-6 work in progress (fixes applied)

Method: re-ran everything (`pytest`, `ruff`, `fault-drill`, `analyze` on all 35 datasets, real LLM, live stack),
read the code paths against plan §8.3-8.4, §10, §11, and turned every suspected defect into a failing test first.

### Findings and fixes

| # | Finding (evidence) | Fix | Test |
|---|---|---|---|
| A1.1 | `.env` still had `LLM_TIMEOUT_SECONDS=120`; the earlier `sed` was killed with its shell. Advanced I timed out on CPU. | set to 300 (value only; key names checked, nothing printed) | real runs below |
| A1.2 | LLM timeouts were retried: 120 s became 240 s before the rules fallback (I run, `adapter_degraded` after 240,204 ms). | `Resilient.call(no_retry=...)`; the LLM adapter never retries a timeout (5xx/429 still retried) | `test_llm_timeout_is_not_retried...`, `test_llm_transient_5xx_is_retried...` |
| A1.3 | Rules fallback did not reserve a budget step; attempts were hard-coded to 2 instead of `policy.agent.max_consecutive_rejections`. | fallback reserves a step; CLI passes the policy value | `test_every_attempt_and_the_fallback_reserve_a_budget_step...` |
| A1.4 | A model claim about a candidate the Signature Check vetoed stayed in `claims` unmarked (a UI could show it as valid). | `vetoed: true` on such claims | `test_claims_about_a_vetoed_candidate_are_marked...` |
| A1.5 | Raw model outputs were not kept anywhere; a rejected output could not be audited after the fact. | `raw_outputs` (verbatim, sha256, explicit truncation) in the evidence manifest only, never in prompts/events | same test |
| A1.6 | Prompt compaction dropped every `false`, including `signed: false` (an unsigned commit is a fact for authorship-ambiguity). | `False` kept for `signed`/`admissible` | `test_unsigned_is_a_fact_the_model_sees...` |
| A1.7 | Injection detector would flag ordinary ops text ("Roll back all canary weights"). | flag only on an agent-directed family or two families together | new negative cases |
| A1.8 | `test_I_...` contained `assert ... or True` (always passes). | removed | — |
| A1.9 | Loki results sorted by `datetime` (µs) lost ns order. | sort on the raw ns timestamp | `test_loki_search_is_bounded_and_sorted` |
| A1.10 | Live load had no degradation path: a Tempo/Loki outage or a spent query budget (40/2 min) crashed the whole analysis. | metrics required (`LiveUnavailable`); logs/traces outage or budget -> labelled gap + `degraded` record, analysis continues read-only | `tests/unit/test_live_degradation.py` (4) |
| A1.11 | Stored evidence queries for logs/spans were not valid LogQL/TraceQL (`trace_id=...`, `trace <id>`), so the drawer could not re-run them. | valid LogQL/TraceQL plus a `rerun` spec on every record; `rerun-evidence` CLI | live run below |
| A1.12 | **Replaying the same dataset twice reused trace/span IDs**; Tempo merged both copies (only 10 traces ever created, tag search found 1 trace). | reversible per-replay ID remap (XOR, key from the replay ID), undone by the live adapter and the re-run | `test_replay_id_remap_is_reversible...`; contract test |
| A1.13 | Fixture gauge evidence read `max 0` but live read `max 0.0` (summary depends on source). | one number formatter | contract test |
| A1.14 | The "failing CLIENT span without SERVER span" join gap named only the *first* such span, so it depended on backend order. | all such spans, grouped per callee, sorted | contract test |
| A1.15 | `load-dataset.sh` deleted only `istio_*|envoy_*` backfills; the merchant series of a previous dataset would leak into the next. | delete every series without a scrape `job` label | live load |
| A1.16 | No architecture guard that the core never names a dataset/record/commit; no proof that re-seeded IDs give the same verdict. | `tests/architecture/test_no_hardcoding.py` (application imports only domain; no fixture ID or SHA literal in domain/application; planted-violation check) and `tests/acceptance/test_reseed.py` (IDs, SHAs, trace/span IDs renamed and time +3 days on A, I, K, P, http2, authorship-ambiguity: same verdict) | 3 + 6 tests |

| A1.17 | The model's question replaced the grounded code question even on a confirmed-shape proposal (real runs on I, Q, P: generic "what other changes could be investigated?"). | `question` is always built from the evidence; the model's is kept as `model_question` (labelled) | `test_grounded_code_question_wins...` |
| A1.18 | Intent was reported on a declined proposal (real run on P: `intent=mistake` with no cause). | no intent when declined | `test_declined_proposal_asks_the_specific_question...` |
| A1.19 | `missing` listed missing traces twice ("none available" and "no span for the failing edge"). | dedupe by signal | same test |

Not changed on purpose: the real run on L was rejected twice because the model ranked `C1` twice. A duplicated
ranking is ambiguous, so the output guard keeps rejecting it (fail closed).

### Checked and found sound (no change)

- Guard order parse -> tool -> policy -> output -> budget; write tools need `dry_run` + `idempotency_key`
  (`test_write_tool_without_dry_run_and_key_is_rejected`); scenario R drill still 9/9 refused, 0 actions
  (`artifacts/evidence/fault-drill-20261204T102152Z/manifest.json`).
- Domain imports only stdlib; `src/` never imports eval labels; no fixture identifiers in core string literals.
- `analyze` exit 0 on all 35 datasets after the changes.

### Verification after A1

- `cd backend && uv run pytest -q` -> **138 passed** (includes 6 live contract tests, run against the stack, not
  skipped); `uv run ruff check .` -> All checks passed.

---

## R6 — R7 Collector stack + R9 live Prometheus/Loki/Tempo adapters (task 6, partial)

**Requirement IDs:** R7 (Collector with otlp + prometheus receivers -> three backends), R9 (bounded live queries,
budget, ACL normalisation, evidence re-run), D6 (replay clock separate), D22 (run-scoped replay).

### Changed paths

- `infra/compose.telemetry.yml` (new): Collector 0.111.0, Prometheus 2.54.1 (remote-write receiver, admin API,
  exemplar storage), Loki 3.2.0, Tempo 2.6.0; host networking so the Path B configs (127.0.0.1) are used unchanged;
  everything bound to 127.0.0.1; no Grafana (port 3000 is taken on this machine).
- `infra/otel/collector.yaml`: second prometheus-receiver job scraping the Collector's own telemetry (127.0.0.1:8888),
  so the receiver is proven live while the plant exporter (:9464, Stream 3) is down (`up == 0`, not absent).
  `infra/loki/loki.yaml`, `infra/tempo/tempo.yaml`: listen on 127.0.0.1, telemetry reporting off, old samples allowed.
- `infra/otel/load-dataset.sh` (new): delete previous backfills, counters -> OpenMetrics -> `promtool` blocks at
  original timestamps (offset 0), then OTLP replay through the Collector.
- `backend/src/ops/adapters/telemetry/replay.py` (new): shift to now by whole minutes, run tag
  `cha_bagan.replay_id`, reversible per-replay ID remap; state in `runtime/telemetry/loaded.json` (gitignored).
- `adapters/prometheus/`, `adapters/loki/`, `adapters/tempo/` (new): bounded range (72 h, 11,000 points, 200 series,
  500 lines, 50 traces), per-incident `QueryBudget` (40 / 2 min) in `adapters/_resilience.py`, breaker + bulkhead via
  `adapters/_http.py`. Scrape gaps stay `None` (`last_over_time(x[59s])`, not PromQL's 5-minute lookback).
- `adapters/fixture/otlp.py`: protobuf-JSON from Tempo (base64 IDs, enum names) normalised like OTLP/JSON.
- `adapters/telemetry/live.py` (new): the same `TelemetryBundle` from live backends; undoes shift and ID remap;
  degradation per A1.10. `adapters/telemetry/rerun.py` (new): evidence drawer re-run.
- `application/evidence.py`: every record carries a valid PromQL/LogQL/TraceQL query and a `rerun` spec; bundle gaps
  and degraded records flow into the case.
- `entrypoints/composition.py`: `telemetry_source()` from `config/adapters.yaml` (`metrics: prometheus` -> live),
  `build_case(..., source=)`. `entrypoints/cli.py`: `replay`, `rerun-evidence`, `--source fixture|live`.
- Tests (new): `tests/unit/test_live_adapters.py` (7), `tests/unit/test_live_degradation.py` (4),
  `tests/contract/test_live_contract.py` (6, skipped with a reason when the stack is not loaded).

### Verification (measured, live stack loaded with scenario I)

- Contract fixture vs live: same onset, window, findings, candidate fits, attribution and join gaps; covered metric
  evidence identical (15 series, including the 2-point scrape gap as unknown); logs identical (4/4); live spans are
  the tail-sampled subset with every error span kept. Uncovered on purpose: latency buckets other than le=300 and the
  merchant series (Stream 1, R8).
- `rerun-evidence advanced/I`: 6/6 stored queries re-run live and match the snapshot, 2 PromQL (`9200` 503 UO,
  `9263` pending overflow), 2 LogQL, 2 TraceQL. Evidence:
  `artifacts/evidence/rerun-evidence-advanced-I-20261204T102050Z/manifest.json` (the 101801Z run shows the Tempo
  range defect before its fix).

### Known gaps (task 6)

- Not done: R7 fault drills (split sampler, dropped exemplars, 90 s Collector outage), live scrape of the plant
  exporter (needs Stream 3's :9464), a change-source adapter other than the fixture one.
- The stack holds one dataset at a time (counters are deleted on load; traces/logs are isolated by run tag).

---

## Real-LLM results so far (qwen2.5:3b, local CPU; local labels from plan §18, not official)

| Dataset | System result | Model's own top pick | Model candidates vetoed by code | Tokens | Time | Evidence |
|---|---|---|---|---|---|---|
| corrected A | a41f9c2, correct | correct | 7c21e0b | 3,626 | 114 s | `attribute-llm-corrected-A-20261204T095957Z` |
| I | d41c9e0, correct | correct | fx-rates-cache decoy | 5,150 | 96 s | `decision-diff-advanced-I-20261204T102343Z` |
| Q | e7c0a11, correct; injection flagged (pattern guard, not by the model) | correct | decoy | 5,244 | 139 s | `attribute-llm-advanced-Q-20261204T102603Z` |
| P | declined, correct | decoy first | decoy | 3,532 | 96 s | `attribute-llm-advanced-P-20261204T102740Z` |
| K | flag ledger.strict-idempotency, correct | correct | 4 (incl. after-onset ConfigMap) | 5,208 | 211 s | `attribute-llm-advanced-K-20261204T103111Z` |
| L | declined + postgresql named, correct | output rejected twice (C1 ranked twice) -> analyzer only, labelled | — | 9,775 | 327 s | `attribute-llm-advanced-L-20261204T103639Z` |
| http2 | 7f0d2c4 http2_stream_limit, correct | correct | 4 | 5,180 | 231 s | `attribute-llm-variant-http2-20261204T104030Z` |

Seven runs is not an accuracy figure; task 7 (calibration with denominators) will produce one. The runs before A1.17
still show the model's question in the `question` field. The 120 s-timeout run on I
(`attribute-llm-advanced-I-20261204T100406Z`) is kept as the A1.2 evidence.

---

## M1 — Merge of `issue2` into `main` (after Stream 1's `d2bede1`)

No textual conflicts. Three cross-stream test interactions resolved:

- **Duplicate test module name**: Stream 1's `tests/unit/test_reseed.py` and this branch's
  `tests/acceptance/test_reseed.py` collide at collection (no `__init__.py` in test dirs). Renamed this branch's file to
  `tests/acceptance/test_reseed_verdict.py`; Stream 1's file untouched.
- **Stream 1's D20 grep found fixture record IDs in this branch's comments** (`domain/evidence.py`,
  `adapters/fixture/evidence.py`). Comments rewritten without IDs; their stricter rule stands.
- **Stream 1's "bare letter = scenario key" heuristic flagged the alias prefixes** `"E"`/`"C"`. They are now named
  constants `EVIDENCE_ALIAS_PREFIX` / `CANDIDATE_ALIAS_PREFIX`, and `test_domain_imports.py` exempts only module
  constants named `*_ALIAS_PREFIX` (any other bare letter still fails). This is the one edit to a Stream 1 file.
- **This branch's architecture test found a real violation in Stream 1's `application/observe.py`** (imports
  `ops.adapters` and `ops.adapters.fixture`; plan §5.2 says application depends only on the domain). Not rewritten
  here; recorded as strict known debt in `tests/architecture/test_no_hardcoding.py` (fails on any new violation and
  when the entry goes stale). Owner: Stream 1.

Verification on the merge result: `uv run pytest -q` -> 193 passed, 5 skipped (Stream 1's DB and `promtool`
integration tests, skipped with their reasons); `ruff check .` clean; `fault-drill` 9/9 refused; `analyze` 35/35 exit 0;
`attribute advanced/I --adapter rules` -> `d41c9e0`; `rerun-evidence advanced/I` 6/6 match on the live stack.

---

## R7a — Calibration scoring and local labels (task 7, partial)

**Requirement IDs:** R14 (calibration with denominators), D20 (labels never read by `src/`).

- `.gitignore`: every local env file is ignored (`.env.*`, root `env`); `.env.example` stays tracked. The hosted
  provider chain from the team's `env` file is now the local `.env` (Groq `qwen/qwen3.8-27b`, fallback
  `openai/gpt-oss-120b`, Gemini); the Ollama settings are kept in `.env.ollama`. Both ignored, values never printed.
- `backend/tests/eval/labels.yaml` (new): one label per dataset (35) from the statement's expected behaviour and the
  plan §18 oracle. Kinds `cause`, `cause_or_abstain`, `abstain`, `no_config_cause`, `unlabelled` (D, H and legacy
  D, H: the oracle names no attributable cause). Labelled "local evaluation, not official".
- `backend/src/ops/application/calibration.py` (new, stdlib only): `Outcome` and `score()`. Case accuracy, attribution
  precision, correct-abstention rate, false-abstention rate, evidence-path validity and the model's own top-1, each
  with numerator, denominator and failing cases; no evaluable case gives `None`, never 0; unlabelled, not-run and
  errored cases are listed.
- Tests (new): `tests/unit/test_calibration.py` (8), `tests/eval/test_labels.py` (27: every dataset labelled once, and
  every labelled ref or ruled-out ref exists as a change candidate in that fixture).

Verification: `cd backend && uv run pytest -q` -> 451 passed, 15 skipped; `uv run ruff check .` clean. Hosted LLM
smoke: `artifacts/evidence/llm-smoke-20261204T130642Z/manifest.json` (Groq qwen3.8-27b, accepted, 1.7 s).

Not done yet: the evaluation runner over all datasets (rules and LLM) and the accuracy report, corrections (D17) and
the post-incident review, the agent loop with the kill switch, the remaining R7 drills, ADR-005.
