# Cloud-OpsBench local evaluation — 2026-12-05

LOCAL EVALUATION, not an official leaderboard submission.

| Item | Value |
|---|---|
| Benchmark | Cloud-OpsBench, https://github.com/LLM4Ops/Cloud-OpsBench, commit `a38ef39616e1d1dfaa497948eb140ce5d58223cc`, MIT |
| Agent | Benchmark's skill-free ReAct agent (`agents/cloudops_agent`), unchanged; max 20 steps, temperature 0 |
| Scorer | Benchmark's `evaluation.evaluate_case`, unchanged |
| Runner | `tools/cloudopsbench/bench.py` (variants: `baseline`, `gate`) |
| Case sample | Seeded (20261205), stratified per category. Pilot: first 3 of a 5-per-category sample = 36 cases. Anchor: 1 per category = 12 cases |
| Models | Pilot `gemini-3.1-flash-lite` (31 keys); anchor `gemini-2.5-flash` (5 keys that can reach it) via Gemini's OpenAI-compatible endpoint, free tier |
| Host | Windows 11, Python 3.14, openai 3.63.0, pydantic 2.14.4 |
| Self-check | `tools/cloudopsbench/test_bench.py` → `ok` |

## Files

- `score-gemini-3.1-flash-lite-k5-t3.json`: the pilot. Baseline vs gate, per-case rows, and the paired summary.
- `score-gemini-2.5-flash-k1-t0.json`: the anchor. Baseline only, for comparison with the published leaderboard.
- `runlog.jsonl`: one row per case run (variant, model, case, status, wall time). Every run had status `ok`.

## Observed

- **Pilot:** baseline JRA 0.50 / ECR 0.50; gate JRA 0.47 / ECR 0.56; JRA wins/losses 1/2.
  - The gate rejected 0 submits during its run.
  - Replayed over baseline answers, it would have rejected 2 of 29.
  - **Result: no measurable effect.**
- **Noise:** two runs of the same agent policy disagreed on JRA in 3 of 36 cases.
- **Anchor:** Online Boutique JRA 0.63 (n=8) vs published 0.65; Train-Ticket JRA 0.75 (n=4) vs published 0.53.

## Deviations and limitations

- A format layer, applied identically to all variants, does three things:
  - strips one outer code fence;
  - converts a Python-literal dict in Action Input to JSON;
  - rebuilds text from Gemini's native tool calls.
- Provider errors rotate keys and retry, so they do not consume an agent step.
- Run stats: the pilot baseline had 3,504 provider errors and the pilot gate 3,730. Almost all were 429 rate limits.
- These are small samples of 754 cases. Free-tier quotas limited scale.
- No API keys appear in these files. Checked with a search for key prefixes.
