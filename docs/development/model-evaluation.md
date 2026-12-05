# Model evaluation and inference experiments

Runtime AI must materially influence validated reasoning. Schema correctness alone does not establish semantic correctness; rules fallback is not successful model reasoning. This guide retains reproducibility lessons without turning old unchecked implementation tasks into product features.

## Entry points

Read [CLI](../../backend/src/ops/entrypoints/cli.py), [composition](../../backend/src/ops/entrypoints/composition.py), [provider adapter](../../backend/src/ops/adapters/reasoning/llm/adapter.py), [local labels](../../backend/tests/eval/labels.yaml) and [evaluation runner](../../backend/tests/eval/run_eval.py). Labels remain outside runtime input and may not be used for training/tuning on the scored set.

Offline reference, not real-model proof:

    (cd backend && CHABAGAN_NO_DOTENV=1 CHABAGAN_REASONING=rules uv run python tests/eval/run_eval.py --adapter rules)

Real-provider evaluation consumes quota and writes manifests. Run only with authorized server-side configuration and deliberately scoped cases/budget; remove stale offline overrides when appropriate:

    (cd backend && uv run python tests/eval/run_eval.py --adapter llm --loop)

The runner also scores retained manifests; inspect `--help` for current options. [public_bench.py](../../backend/tests/eval/public_bench.py) supports separate supplied cases/predictions; bundled synthetic examples are not a published benchmark result.

## Paired experiment protocol

1. Record code, prompt/schema mode, configuration, ordered cases and exact candidate/evidence context digests. Archive outputs promptly so colliding manifest names cannot overwrite a paired observation.
2. Isolate child environments. Explicit local-only profiles must not inherit hosted fallbacks; a comparator must not silently substitute another provider. Record requested and independently returned identities, model artifact revision/hash and runtime configuration.
3. Pair identical contexts and validators. Separate warm-up, inference-call latency, whole-command time, queue delay and time-to-failure. Do not present a plan's illustrative chart values as measurements or acceptance targets.
4. Include all failed, rejected, timed-out, fallback and unlabelled attempts in the appropriate denominators. Separate raw accepted model, guarded-system and deterministic-reference outcomes; never credit rules fallback to the requested model.
5. Attribution-only experiments do not execute plant actions, mutate incidents, merge Git PRs or bypass human review. Slow inference must not hide lease/budget/restart limitations.
6. Report evidence resolvability separately from semantic support. Inspect the current scorer's support proxy; a resolvable ID alone does not establish independent relevance/causal support.
7. Missing provider usage stays unknown. Do not invent hosted FLOPs, unmatched-pair speedups or general model superiority from a small synthetic sample. Record timeout/retry/scope deviations with results.

## Historical pilot

A real [pilot report](../../artifacts/evidence/benchmark-2h-20261204T181722Z/report.md), [ledger](../../artifacts/evidence/benchmark-2h-20261204T181722Z/ledger.md) and archived harness exist. They supersede earlier plans' zero-sample state for that planning task. This cleanup did not rerun the experiment or verify current model aliases.

The frozen report distinguishes rejected local generations, comparator quota failures and labelled deterministic-system success. Do not turn system success into model accuracy or claim paired speed comparisons without comparable successful pairs. Root local-model documents are historical proposals; they do not establish browser inference, a trained router, new compaction or durable-budget redesign.

Earlier notes disagree about metric-plus-trace versus metric-plus-trace-or-log attribution evidence. Compare the current guard policy and official R2 explicitly; reorganization does not authorize weakening either. Sparse input may correctly decline despite a local label naming a cause. See [R2](../requirements/R02.md), [limits](../project/limitations.md) and [model ADR](../architecture/adr/005-runtime-model-guardrails.md).

## Cloud-OpsBench report

The [Cloud-OpsBench report](benchmarks/cloud-opsbench.md) and its offline [chart companion](benchmarks/cloud-opsbench.html) state that no Cloud-OpsBench evaluation has run in this repository yet. Every value carries a provenance mark: [M] measured and archived, [R] team-reported pending its artifact, [P] projected. Only [M] values are measurements; present [P]/[R] values with their marks, never as results or as evidence of fine-tuning. Replacing a projection requires the report's §11 protocol: the real public dataset, evaluation-only labels, the scorer in `backend/tests/eval/public_bench.py`, authorized scope and archived per-case outputs.

