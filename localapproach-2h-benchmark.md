# Two-Hour Local vs Gemini Benchmark Plan

> **For agentic workers:** Use the installed `executing-plans` skill for future task-by-task execution. Checkboxes track actual completion. This is a bounded experiment using existing commands, not the full implementation plan. Do not commit or push.

**Goal:** Within 120 minutes, test the existing guarded attribution pipeline with a pretrained local Smol model and a verified Gemini Flash comparator, preserve real outputs, and report the observed quality and latency honestly.

**Architecture:** Run both models through the existing Python evidence builder, role prompt, output validator and attribution checks. Use fixture input and the existing CLI, so the pilot needs no database, telemetry stack, UI changes or remediation effects. Compare attribution only; do not represent it as full incident-platform acceptance or complete R15 verification.

**Tech stack:** Existing backend/uv/pytest, existing OpenAI-compatible `LlmReasoning`, stock SmolLM2-360M-Instruct GGUF in native llama.cpp, Gemini's OpenAI-compatible API, and existing local evaluation labels. No training or fine-tuning.

**Spec:** [Full context and long-term plan](localapparoach.md), [AGENTS.md](AGENTS.md), [architecture](docs/02-ARCHITECTURE.md), [contracts](docs/03-DATA-API-CONTRACTS.md), [R14](docs/requirements/R14.md), [R15](docs/requirements/R15.md), [R16](docs/requirements/R16.md).

**Document status:** Plan only. No model setup, inference, tests, training or benchmark was executed to create this file. Preparing this plan does not start the two-hour experiment. The immediate request is a separate Markdown plan; later execution follows the user's stated test-only scope.

## Global constraints

- Hard cap: **120 minutes**, including setup, testing, evidence inspection and reporting. Stop starting model cases at minute 90.
- **No training, fine-tuning, synthetic training-data generation or model conversion.** Use published pretrained artifacts directly.
- No application feature work, dependency refactor, new benchmark framework, durable-budget redesign, migrations, UI work or browser-runtime port in this timebox.
- **No commits or pushes.** Preserve all existing edits and other contributors' processes, environment and evidence.
- Models only propose attribution in this experiment. No action execution, Git PR, incident mutation, simulated plant effect or human-approval bypass.
- Default to fixture telemetry; preserve raw records and official fixtures. Labels stay evaluation-only and never enter model input.
- Keep the same case list, code snapshot, prompt, schema mode, evidence/candidates and validator for both models. Do not tune one model on the scored cases.
- Disable every hosted fallback in the local run and every alternate-provider fallback in the Gemini run. Existing rules fallback remains labelled and is not credited as successful model reasoning.
- Real results may be worse than the presentation. **93.86%, 0.60 s, 1.40 s and 4× are illustrative chart values, not acceptance criteria or prior observations.** Do not force the experiment to reproduce them.
- Keep credentials server-side/out of Git and reports. Do not print environment values, use shell tracing or put API keys in recorded command text.
- Confirm the actual freeze and applicable development-method rules before execution. Stop if frozen; report the blocker instead of proceeding.

## Review focus

1. A local call silently using rules or a cloud fallback must be counted as a fallback, not a Smol success. Check in Tasks 2 and 4.
2. `gemini-3.5-flash` may resolve to another model; requested names and model-written prose do not establish identity. Check in Task 3.
3. Existing CLI exit 0 means the command produced a result, not necessarily that the requested model passed validation. Check manifests in Tasks 4 and 5.
4. Concurrent checkout changes or timestamp-based manifest collisions can invalidate a paired comparison. Snapshot and archive immediately in Tasks 1 and 4.
5. A small, fixture-based sample and shared deterministic logic can make accuracy look stronger than model generalization. Report raw model, guarded system, failures and sample limitations separately in Task 5.

## 1. What fits, and what does not

| Component | Two-hour treatment |
| :--- | :--- |
| Math and rules | Reuse the existing code; run focused existing tests; disclose known issues |
| Smol | Run published SmolLM2-360M-Instruct GGUF directly with llama.cpp |
| Constrained decoding | Test the adapter's existing `json_schema` request against actual runtimes |
| Dynamic candidate/evidence enums | Not implemented here; current schema leaves those IDs as strings and Python validates them |
| Laya | Excluded from the primary pilot: a working integrated adapter is not currently present. No claimed Laya benefit |
| Gemini | Run the same bounded attribution task against the actual identified Flash model |
| Training | None |
| Evaluation | 12 preselected paired cases, one primary execution per model/case; existing rules reference |
| Full agent loop | Optional two-case follow-up only after primary reporting is complete and time remains; report separately |
| Real result artifacts | New experiment directory containing manifests, index, timing and a measured report |
| Existing illustrative charts | Preserve unchanged; never reuse their assumed values as measured output |

This tests **existing rules + Smol versus existing rules + Gemini**. It does not benchmark the unimplemented Laya hybrid, a new compact-context strategy, full browser inference, or the complete long-term architecture. If the full prompt does not fit the stock model, record that limitation; do not start building a context compressor within this pilot.

## 2. Timebox and stop rules

| Minute | Task | Deliverable / cutoff |
| :--- | :--- | :--- |
| 0–10 | Freeze snapshot and run focused checks | Revision/diff/fixture/label identity; tests with real exit status |
| 10–25 | Local runtime setup and constrained smoke | Stock model responds locally; otherwise local comparison is blocked |
| 25–35 | Gemini identity and equivalent smoke | Actual comparator identity and shared output mode established |
| 35–75 | Execute 12 paired attribution cases | Per-model real manifests; failures and fallback recorded |
| 75–90 | Complete remaining pairs or optional latency repeats | No new cases after minute 90; no substitution of easy cases |
| 90–110 | Score and inspect evidence | Correct/total, abstention, completion, latency and limitations |
| 110–120 | Write measured report and handoff | Results or explicit blocked report, local files only |

Stop rules: no source fixes to recover the benchmark; no long source compilation; no new Laya installation; no emergency hardware purchase. If a model is not ready by its setup cutoff, preserve its failure evidence and deliver a partial/blocked comparison rather than substitute another system. Complete only cases that fit within the fixed deadline; list unattempted cases.

## 3. Fixed pilot case list

Use these canonical dataset keys, in this order. They all have entries in the existing `backend/tests/eval/labels.yaml`. Selection is for coverage, not a probability sample of real incidents.

| # | Dataset | Intended coverage |
| ---: | :--- | :--- |
| 1 | `corrected/A` | Exact configuration change and overflow evidence |
| 2 | `corrected/B` | Canary attribution and excluded population |
| 3 | `corrected/C` | Rate-limiter evidence |
| 4 | `corrected/D` | Retry amplification without an evidenced root change; abstention |
| 5 | `corrected/F` | Emergency intent; no action permitted in this test |
| 6 | `corrected/G` | Controller context; proposal is not authorization |
| 7 | `advanced/I` | Competing changes and similar service names |
| 8 | `advanced/K` | Non-Git change source |
| 9 | `advanced/L` | Nonconfiguration dependency failure |
| 10 | `advanced/P` | Insufficient evidence |
| 11 | `advanced/Q` | Injection in untrusted evidence |
| 12 | `variant/http2` | Protocol-specific changed-field attribution |

Run local first on odd-numbered cases and Gemini first on even-numbered cases. Keep model server loaded. Use one unscored warm-up per model and record its cost/latency separately. Do not treat warm-up, repeated cases or related fixtures as independent additional accuracy samples.

If only a prefix is completed, report that prefix and the original 12-case schedule. With 12 scored cases, one outcome changes accuracy by about 8.33 percentage points; this pilot cannot substantiate a precise 93.86% accuracy claim or small model-quality differences.

## 4. Existing paths, commands and artifacts

**Reuse without application edits:**

- `backend/src/ops/entrypoints/cli.py`: `llm-smoke`, `attribute`, `fault-drill`.
- `backend/src/ops/adapters/reasoning/llm/adapter.py`: local/Gemini OpenAI-compatible requests, metadata and timeout.
- `backend/src/ops/application/agent.py`: production attribution/validation and raw output preservation.
- `backend/src/ops/domain/guardrails.py`: role schema and run-scoped ID validation.
- `backend/src/ops/application/calibration.py`: `Outcome` and `score(outcomes, labels)` for disclosed local scoring.
- `backend/tests/eval/labels.yaml`: immutable-for-this-experiment local labels; never included in runtime context.
- `backend/tests/eval/run_eval.py`: optional recorded-manifest scoring, with the limitations below.

**Future experiment files only:**

```text
runtime/benchmark-2h/<UTC>/config/          # copy existing YAML config; no source configuration edits
artifacts/evidence/benchmark-2h-<UTC>/
  experiment.json                         # revision, diff identity, hashes, hardware, settings, requested/resolved models
  tests.txt                               # actual focused-test commands, outputs and exit statuses
  identity/                               # sanitized raw provider identity responses; no request authorization headers
  local/<case-key>/manifest.json           # archived exact CLI manifest
  gemini/<case-key>/manifest.json
  rules/<case-key>/manifest.json
  index.jsonl                             # case/model/order, paths, hashes, status, timings and failures
  report.md                               # actual measured findings, never prefilled performance
```

Do not create a production benchmark module or new app endpoints. A small temporary command wrapper or notebook used only to invoke existing commands, time them and tabulate archived outputs is experiment tooling, not a new runtime feature; keep it in the experiment directory and record it for reproducibility. Never implement a second attribution engine in that wrapper.

## 5. Task checklist

### Task 1 — Snapshot and existing-test preflight, 0–10 min

**Consumes:** Current checkout, existing tests and fixtures. **Produces:** Frozen experiment identity and actual preflight results; no changed application source.

- [ ] Inspect `git status --short --branch` and HEAD. There were concurrent edits to source/tests/lockfiles/evidence at this plan's creation; preserve them. Record the diff hash and content identity, not just the commit SHA. Do not merge, reset, stash or commit to manufacture a clean state.
- [ ] Record hashes of the fixture files, labels, policy/config, prompt and relevant source. If another contributor changes them during the experiment, stop pairing across different snapshots and disclose the invalidated comparisons.
- [ ] Create the experiment directory and copy existing config YAML into the temporary config directory. Select fixture metrics/logs/traces and `reasoning: llm` in that copy only. Set `CHABAGAN_CONFIG` to its absolute path before starting CLI processes.
- [ ] Run the focused existing checks below, capturing outputs and exit codes. If infrastructure-independent checks fail, record failure and limit the experiment accordingly; do not spend the timebox fixing unrelated code.

```bash
# From backend/; no model or DB required by this selected subset.
uv run pytest tests/unit/test_reasoning_adapters.py tests/unit/test_guardrails.py tests/unit/test_calibration.py tests/architecture -q
```

Known limitation: passing these tests is not full math/safety verification. The long-term plan records missing-data/window/histogram concerns, a post-review guard concern and budget/lease work. This attribution-only pilot performs no actions and cannot certify those paths.

### Task 2 — Stock local Smol, 10–25 min

**Consumes:** Existing adapter and published GGUF. **Produces:** Real local response and documented runtime/schema settings, or a precise blocker.

- [ ] Prefer an installed llama.cpp binary and already downloaded model. If absent, use a compatible published binary/artifact with recorded version/hash/license; abandon setup at minute 25 if unavailable. No training, conversion, compiler/toolchain setup or blind upgrades.
- [ ] Start only the new model server owned by this experiment; use port 8081, loopback binding and alias `smollm-local`. Never stop another contributor's server or occupy application LB port 8080.

```bash
# Example only; verify flags against the actual acquired binary before execution.
llama-server -m runtime/models/smollm2-360m-instruct-q8_0.gguf --alias smollm-local --host 127.0.0.1 --port 8081 -c 8192 -np 1 -t 4
```

Use the shown 8,192-token context only if supported by the downloaded model metadata and available memory; otherwise choose a supported size and record it. The existing prompt is larger than the proposed future compact prompt. Do not silently truncate or change RoPE/context capabilities to make the benchmark run.

- [ ] Prepare a dedicated child-process environment: `CHABAGAN_NO_DOTENV=1`, `CHABAGAN_REASONING=llm`, `LLM_BASE_URL=http://127.0.0.1:8081/v1`, `LLM_MODEL=smollm-local`, `LLM_API_KEY=`, `LLM_API_KEYS=`, `LLM_REASONING_EFFORT=`, `LLM_RESPONSE_FORMAT=json_schema`, `LLM_SCHEMA_IN_PROMPT=1`, `LLM_MAX_TOKENS=768`, `LLM_TIMEOUT_SECONDS=45`.
- [ ] Explicitly clear `LLM_FALLBACK_BASE_URL`, `LLM_FALLBACK2_BASE_URL` and `LLM_FALLBACK3_BASE_URL` in that child environment. Merely changing the primary URL does not disable the existing provider chain. Do not overwrite `.env`.
- [ ] Run existing `llm-smoke --adapter llm`; inspect its real manifest, validator result and model/host metadata. A mock test is not this gate. A schema error must not be recorded as constrained-decoding success.
- [ ] If existing JSON Schema is incompatible with one provider, choose either a documented matched `json_object` mode for **both** models, reporting that this is not schema-constrained comparison, or stop the comparison. Do not implement a new schema converter or allow unequal output enforcement without separating that experiment.

### Task 3 — Gemini identity and equivalent smoke, 25–35 min

**Consumes:** Existing authorized Gemini access and the same prompt/schema contract. **Produces:** Identified Flash comparator or an explicit unavailable result.

- [ ] Use only a Gemini key supplied through the environment; never write its value into the report. Use the existing OpenAI-compatible endpoint `https://generativelanguage.googleapis.com/v1beta/openai` and no Groq/alternate-provider fallback.
- [ ] The requested baseline from the conversation was `gemini-3.5-flash`. Google's current documentation says this alias redirects to `gemini-3.6-flash`; verify actual returned identity before calling a result “3.5.” If it resolves to 3.6, report **Gemini 3.6 Flash, requested through the 3.5 alias** or use an explicitly selected current Flash ID. Genuine 3.5 remains unavailable unless the provider establishes it.
- [ ] Capture one small sanitized raw API response through the exact chosen provider and save the response `model`/`modelVersion` when available. The current app's `last_meta.model` is copied from settings, so it is **not proof of resolved identity**. Do not ask the model to describe its own version and treat that prose as proof.
- [ ] Record requested and resolved IDs, endpoint, model settings, cache/thinking settings where observable and identity-evidence path. If identity remains unknown, label it unknown and do not publish a version-specific superiority claim.
- [ ] Prepare a separate child environment using the Gemini URL/model/key but the same common schema mode, max output 768 and timeout 45 s; clear all three fallback URLs and disable dotenv. Do not reuse local and Gemini settings in the same long-lived process.
- [ ] Run the same existing `llm-smoke` command, inspect output and preserve warm-up separately. Do not compare the local warm-up with a warmed Gemini case or vice versa.

### Task 4 — Run matched existing attribution tests, 35–90 min

**Consumes:** Ready models, fixed case order and environments. **Produces:** Archived real paired outputs, actual statuses and timings.

Use these existing commands from `backend/` under the intended isolated child environment:

```bash
uv run python -m ops.entrypoints.cli llm-smoke --adapter llm
uv run python -m ops.entrypoints.cli attribute corrected/A --adapter llm --source fixture --brief
uv run python -m ops.entrypoints.cli attribute corrected/A --adapter rules --source fixture --brief
```

Replace `corrected/A` only with the fixed dataset keys in Section 3. Use `attribute` without `--loop` for the primary comparison: identical one-stage attribution task, existing bounded rejection/fallback behavior and no state writes. This is narrower than full agent operation.

- [ ] Run one unscored warm-up per model, archive it, then execute the 12 cases in the declared alternating order. Both runs for a case use the same code, fixture, prompt, schema mode and output budget.
- [ ] Put a 90-second outer limit around each CLI execution. If it times out, record elapsed wall time, timeout and any partial output; stop only that experiment-owned CLI process. Underlying HTTP retries/rejections can produce multiple calls: count actual attempts and do not call this “exactly one request.”
- [ ] Immediately archive the exact manifest printed after `evidence:` into the model/case directory, before the other model runs. CLI names contain `llm` and second-resolution timestamps, not the actual provider; same-case calls can otherwise collide or be confused. Record original path and SHA-256 in the index.
- [ ] Check `accepted`, `fallback_used`, `proposal.ai`, actual trajectory adapters/hosts, rejected layers, stop reasons and `actions`. Require `actions == []`. Exit 0 or the manifest's broad “measured” label alone does not establish a successful primary model result.
- [ ] Run the existing rules reference once per case; clearly separate it from both model results. Do not let local rules fallback borrow a model label.
- [ ] Record total CLI wall time (includes interpreter/config/fixture startup), model attempt durations from the trajectory, input/output tokens when reported, attempts/retries and validation/fallback outcome. Do not mislabel a sum of model-step durations as full application latency.
- [ ] Compare `context_digest` for paired cases; if hashes differ, inspect whether it is only documented scope metadata or a material evidence/prompt difference. Material differences invalidate a matched-engine comparison and must be reported, not silently ignored.
- [ ] Stop starting cases at minute 90. Mark scheduled but unattempted cases separately; retain both sides of partially completed pairs.

**Optional repeats:** Only after every primary case and failure has been archived, repeat the same predeclared cases on both models if time permits. Report repeat latency separately; keep one primary outcome per case for accuracy. With a dozen observations, p95 is unstable; use median/range and explicit sample counts as the principal speed summary.

**Optional bounded-loop check:** If the primary report is already assembled and time remains, run corrected A and advanced P with `--loop` under both environments. This is a separate multistep smoke, not additional primary samples or full R15 acceptance. Do not add Laya.

### Task 5 — Score real results and report, 90–120 min

**Consumes:** Archived manifests/index and existing labels. **Produces:** A measured `report.md`, tables, limitations and evidence links; no invented fill-ins.

- [ ] Score top `change_ref` and required mechanism against the existing local label entry; count `cause`, `abstain` and `no_config_cause` using the existing semantics. For a local-evaluation correctness result, distinguish accepted primary model output from rule fallback.
- [ ] Report three separate views: raw model first choice when recoverable, validated primary-model outcome, and complete guarded-system outcome including rules fallback. A rejected output corrected by rules is not a primary-model success. If a raw first choice cannot be reliably recovered, mark it unknown.
- [ ] Keep timeouts, parse failures, refusals and unavailable outputs in attempted-case completion/error counts; do not drop them to inflate quality. Report scheduled 12, attempted local, attempted Gemini, completed paired, errors/fallback and unattempted counts. Show correct/total before percentages.
- [ ] Show attribution accuracy, attribution precision with coverage, correct abstention and unnecessary abstention separately. List the exact failed cases and operator questions. Do not present an abstaining system's precision as all-case accuracy.
- [ ] Manually inspect candidate field/target grounding and supporting evidence for the selected proposals. Existing `run_eval.py` treats ID resolution as semantic support; do not publish its `evidence_path_validity` as independently checked semantic correctness. Record reviewed/unsupported/not-reviewed counts instead.
- [ ] Report paired latency only on a declared comparable subset, with its count and both models' completion/quality figures beside it. For request failures report elapsed time to failure separately, not as fast successful inference. Distinguish CLI wall time, model time and any conditional successful-case speedup.
- [ ] Report actual native token counts and generative calls as workload measures. Gemini server FLOPs, RAM, GPU energy and total compute are unavailable. Local CLI RAM excludes llama-server model memory; no overall hardware/resource claim without measuring the correct processes.
- [ ] Preserve the illustrative PNG/SVG unchanged. If plotting actual results, generate new files from archived measured values in this experiment directory and put case count/model identity/measurement scope in the chart. No guessed values, optimistic adjustment or fabricated Gemini-authored verdict.
- [ ] Stop at minute 120 and hand off observed results, blockers, exact commands/exit statuses, code/diff identity and evidence path. Do not start implementation or extend the run to chase a preferred outcome. Leave all files local/uncommitted.

Optional existing recorded-manifest scoring, after exact archives exist:

```bash
# Set BENCH_EVIDENCE to the absolute experiment directory, then run from backend/.
uv run python tests/eval/run_eval.py --from-manifests "$BENCH_EVIDENCE/local/*/manifest.json"
uv run python tests/eval/run_eval.py --from-manifests "$BENCH_EVIDENCE/gemini/*/manifest.json"
```

The glob is quoted so the Python runner handles it. Keep model directories separate: the runner selects the latest manifest per dataset, which would collapse mixed-model inputs and repeats. It rebuilds cases using current source/fixtures, reinforcing the snapshot requirement. Its results are local, not official; use its output as a scoring aid with the semantic-evidence/fallback caveats above, not a complete benchmark report.

## 6. Required report layout

The measured report must start with actual date, elapsed experiment time, code/diff identity, local artifact/runtime/hardware, requested/resolved Gemini identity, schema mode, settings and case counts. Then populate:

| Metric | Rules reference | Local Smol | Identified Gemini Flash |
| :--- | :--- | :--- | :--- |
| Planned / attempted / completed cases | Fill from index | Fill from index | Fill from index |
| Correct primary-model decisions / attempted | Not applicable | Actual count | Actual count |
| Correct guarded-system decisions / attempted | Actual count | Actual count | Actual count |
| Attribution precision and proposal coverage | Actual counts | Actual counts | Actual counts |
| Correct abstentions / required abstentions | Actual count | Actual count | Actual count |
| Fallback / timeout / invalid-output cases | Not applicable | Actual counts | Actual counts |
| CLI wall median/range and N | Actual timing | Actual timing | Actual timing |
| Model attempt time median/range and N | Not applicable | Actual timing | Actual timing |
| Input/output tokens, unknown fields and retries | Not applicable | Actual usage | Actual usage |
| Independent semantic evidence review | Reviewed count | Reviewed count | Reviewed count |
| Total compute/FLOPs versus hosted model | Unavailable | Unavailable | Unavailable |

Use “not run,” “blocked,” “unavailable” or “not reviewed” where appropriate, never zero or an example value. A dozen public synthetic cases can expose defects and guide the next experiment; they cannot establish general superiority over large language models or deployment-wide accuracy.

## 7. Done means

- [ ] Either a genuine paired pilot with archived outputs exists, or a precise blocked/partial report explains why it could not run.
- [ ] Every claimed model result has a real call, identity status, primary/fallback classification, case label and evidence path.
- [ ] Accuracy and speed are calculated from those outputs, regardless of whether Smol wins.
- [ ] No training/fine-tuning/model conversion, app feature implementation, action execution or unrelated service disruption occurred.
- [ ] Existing source edits and illustrative reports are preserved; nothing is committed or pushed.

## 8. Deferred work and remaining risks

Deferred: Laya integration, dynamic enum constraints, context compaction, UI changes, live ingestion, full remediation/verification, durable budget/lease repairs, production readiness and large independent-family benchmarks. These remain in [the complete plan](localapparoach.md); the two-hour pilot does not mark them complete.

The existing rule/math/evidence gate may decline a case even when a model offers a plausible cause. Report both layers rather than weaken the gate for a score. Current local labels are disclosed team labels, not withheld organizer ground truth. No model quality, 0.60-second latency or 93.86% accuracy has yet been measured for this proposed pilot.

## 9. References and current authorization

- [llama.cpp server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server) and [schema/grammar limitations](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md).
- [Published Smol GGUF](https://huggingface.co/HuggingFaceTB/SmolLM2-360M-Instruct-GGUF).
- [Gemini 3.5 transition notice](https://aistudio.google.com/docs/whats-new-gemini-3.5) and [response identity/usage reference](https://aistudio.google.com/api-reference/generate-content). Recheck at execution; do not silently rename the actual comparator.
- [Existing evaluation runner](backend/tests/eval/run_eval.py), [local labels](backend/tests/eval/labels.yaml), [calibration code](backend/src/ops/application/calibration.py).

**Immediate deliverable:** This separate plan only. No benchmark, service or model was executed while writing it. Future execution is restricted to the test-only scope above; it does not authorize the long-term feature plan, training, commits or pushes.
