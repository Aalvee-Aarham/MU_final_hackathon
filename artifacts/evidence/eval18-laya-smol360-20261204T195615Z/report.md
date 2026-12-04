# 18-step pipeline, Laya + SmolLM2-360M, all 35 cases (local labels, not official)

Run: 2026-12-04 19:56:15Z to about 20:25Z, branch `slm` (uncommitted working tree), adapter `laya_smol`, `attribute <case> --loop`.
- Step 8: Laya `convaiinnovations/laya@ed6524f5ce89` (classic English encoder, no fine-tuning), loopback :8092.
- Steps 9-12: SmolLM2-360M-Instruct q8_0, llama.cpp b12992, loopback :8081, closed per-request JSON schemas.
- Host: i5-1135G7, CPU only. No hosted provider used. Rules fallback used in 0/35 cases.
- Driver: `tools/smoke_hybrid.sh laya_smol <35 datasets>` (log in `run.log`).
- Scenario A rerun after the eval: `artifacts/evidence/investigate-laya_smol-corrected-A-20261204T203632Z/` (correct, a41f9c2, 18 s).
- Manifests: `manifests/` (35 files, copied from `artifacts/evidence/investigate-laya_smol-*`).
- Score: `uv run python tests/eval/run_eval.py --from-manifests "../artifacts/evidence/eval18-laya-smol360-20261204T195615Z/manifests/*.json"` -> `artifacts/evidence/eval-manifests-20261204T202534Z/report.json`.

| Metric | Laya + SmolLM2-360M | Rules only (eval-rules-20261204T151221Z) | Hosted (eval-manifests-20261204T151824Z) |
|---|---|---|---|
| case_accuracy | 19/35 = 54.3% | 34/35 | 32/35 |
| attribution_precision | 9/9 | 25/25 | 23/24 |
| correct_abstention_rate | 9/9 | 9/9 | 9/9 |
| false_abstention_rate | 16/25 | 1/25 | 2/25 |
| evidence_path_validity | 51/51 | 201/201 | 194/194 |
| model_top1 (first valid vote) | 24/25 | n/a | 23/25 |

Decisions: propose 9, abstain 2, request_review 24. No wrong cause was proposed.

Why 16 cause cases became request_review (code decisions, step 10-11):
- 13: the permuted votes disagreed (11 of them: votes 1-2 agreed, the third, rotated order, picked another candidate).
- 3: the cited predictions did not hold (advanced/I, variant/gitops-revert-conflict: failing_service contradicted;
  advanced/J: predictions had no data). plain A: one vote returned request_review.

Caveat on model_top1: the first vote shows candidates in the rules' analyzer order, and 50/75 valid votes picked the
first-shown candidate, so model_top1 overlaps with the rules ranking. The reversed-order vote agreed with the first
vote in 22/23 cases.

Latency (trajectory `duration_ms`): Laya triage median 744 ms (n=95); predictor 6.8 s (n=33); proposer 16.7 s (n=75);
explainer 6.4 s (n=35). Generative tokens per call median 1417 (n=143). Wall per case median 61 s (7-93 s), total
1734 s for 35 cases.

Not changed after seeing results: the unanimity rule, schemas and prompts are as they were at the start of the run.
