# Two-hour local vs Gemini pilot — measured report

Local evaluation on 12 public synthetic cases with team labels (`backend/tests/eval/labels.yaml`), not official
ground truth. These results can show defects and guide the next experiment. They cannot show that one model is better
than another in general.

## Run identity

| Item | Value |
| :--- | :--- |
| Date | 2026-12-04 (UTC). Experiment start 18:17:22Z (minute 0); schedule 18:37:11Z–19:04:05Z; report written about minute 55–60 |
| Code | HEAD `7683376` at start (branch issue5, later renamed `slm`); content snapshot in `snapshot-start.txt`. Focused preflight: 55 passed (`tests.txt`) |
| Host | Intel i5-1135G7 (4 cores / 8 threads), 31 GiB RAM, no GPU, Linux |
| Local runtime | llama.cpp release b12992 (`llama-server` 1.1.1-dev, commit a274a3948), sha256-verified release asset; `-c 8192 -np 1 -t 4`, bound to 127.0.0.1:8081 |
| Local model | HuggingFaceTB/SmolLM2-360M-Instruct-GGUF @ `593b5a2e`, `smollm2-360m-instruct-q8_0.gguf`, sha256 `48ab3034…50201` (matches the HF LFS oid); stock, no conversion or tuning |
| Gemini | Requested `gemini-3.5-flash` through the OpenAI-compatible endpoint. The native `generateContent` response reports `modelVersion: gemini-3.6-flash`, and the 429 body names model `gemini-3.6-flash`. Reported as **Gemini 3.6 Flash, requested through the 3.5-flash alias**. The OpenAI-compatible response only echoes the requested name |
| Common settings | `json_schema` response format, schema also stated in the prompt, max output 768 tokens, model timeout 120 s, outer CLI limit 300 s (ledger R1; plan values were 45 s / 90 s), Gemini `reasoning_effort=none` (R2), no fallback provider |
| Command | `attribute <case> --adapter llm --source fixture --brief` (rules reference: `--adapter rules`), from `backend/`, with an isolated child environment (`tools/run_case.py`) |
| Pairing | `context_digest` is identical for local and Gemini in 12/12 cases, so both models received the same context |

## Results

| Metric | Rules reference | Local SmolLM2-360M | Gemini 3.6 Flash (via 3.5 alias) |
| :--- | :--- | :--- | :--- |
| Planned / attempted / completed cases | 12 / 12 / 12 | 12 / 12 / 12 (CLI finished; no outer timeout) | 12 / 12 / 12 (CLI finished) |
| Correct primary-model decisions / attempted | Not applicable | **0 / 12** | **1 / 12** (corrected/C) |
| Correct guarded-system decisions / attempted | 12 / 12 | 12 / 12 (all 12 answered by labelled rules fallback) | 12 / 12 (11 answered by labelled rules fallback) |
| Attribution precision and proposal coverage | 9/9 correct; 9/12 cases proposed | Primary model: no accepted proposal (0/12). System: 9/9, coverage 9/12 (rules) | Primary model: 1/1, coverage 1/12. System: 9/9, coverage 9/12 |
| Correct abstentions / required abstentions | 3 / 3 (D, P abstain; L no config cause) | Primary model: 0 / 3. System: 3 / 3 (rules) | Primary model: 0 / 3 (all three were 429). System: 3 / 3 (rules) |
| Fallback / timeout / invalid-output cases | Not applicable | 12 fallback / 0 timeout / 12 invalid output (24 of 24 generations rejected by the output guard) | 11 fallback / 0 timeout / 0 invalid output; 11 provider-unavailable (HTTP 429) |
| CLI wall median and range, N | 0.245 s (0.165–0.452), N=12 | 124.2 s (89.5–177.0), N=12 | Successful case: 26.1 s (N=1). Failures: time to failure 0.90 s (0.71–1.94), N=11 |
| Model attempt time median and range, N | Not applicable | 59.8 s (38.8–112.4), N=24 generations, all rejected | Success: 25.6 s (N=1). 429 failures: 0.63 s (0.43–1.59), N=11 |
| Input/output tokens, unknown fields and retries | Not applicable | Per generation in+out median 5,221 (4,093–6,997), N=24. Output was 768 = the budget in 25/25 logged generations. 2 calls per case (first + one retry) = 24 calls | Case C: 3,476 tokens in+out. Unknown for 11 cases (no response). 1 call per case |
| Independent semantic evidence review | 0 of 9 proposals reviewed | No accepted model proposal to review | 1 of 1 reviewed in part (see below) |
| Total compute/FLOPs versus hosted model | Unavailable | Unavailable. Point measurement: llama-server RSS 3.32 GB after the run (`ps`). CLI process memory not measured | Unavailable |

Required actions: `actions == []` in all 36 primary runs.

## What happened

### Local SmolLM2-360M

Every primary-model attempt failed. In all 12 cases, both the first generation and the retry ran to the full 768-token
budget and ended as unterminated JSON. The output guard rejected both with "malformed JSON: Unterminated string", and
the labelled rules fallback answered. The model loops instead of closing the structure. For example:

- corrected/B: 138 of 154 JSON strings in the first output are `"E12"`.
- corrected/A: the `contradicting` list repeats the `supporting` list.

The llama.cpp `json_schema` grammar kept the output syntactically on track, but it does not stop repetition.

The smoke diagnostic with a 150 s timeout showed the same pattern: candidates C1…C11 were invented, mechanism names
were used as evidence, and output stopped at max tokens. On this CPU, generation ran at a median of 16.7 tokens/s
(11.7–28.4) and prompt processing at 94.6 tokens/s (66.2–139.6), from the llama-server log. Each case cost 90–177 s
of wall time for no accepted output.

Raw first choice (validated): unknown in 12/12, because no output parsed.

Unvalidated diagnostic only, not a model result: the first `ranking` entry in the truncated text named the labelled
cause in 9/9 cause cases. In all 3 abstention cases it named a change instead of declining:

- D: `5d8e1aa`, the retry amplifier the label says is not the cause.
- L: `merchant-portal.dark-mode`, although no configuration change is the cause.
- P: `unknown`.

I did not analyse candidate position or recency bias. Candidate IDs are assigned chronologically, and the picks were
C1, C2, C4, C5 and C6. With broken evidence lists and no parse, this column must not be read as accuracy.

### Gemini

Gemini was quota-blocked for most of the run. The pre-run smoke (120 s timeout) returned a valid step in 39.2 s
(2,556 in / 312 out tokens). Of the 12 scheduled cases:

- 1 (corrected/C) returned an accepted, correct proposal: `e19b7d3`, local rate limit, 25.6 s.
- 11 returned HTTP 429 "You exceeded your current quota" within about 1 s. Each was answered by the labelled rules
  fallback and is not credited to Gemini.

The one full 429 body captured (probe at 18:40:54Z, `identity/gemini-probe-…-184054.json`) names the free-tier daily
limit of 20 `generate_content` requests for `gemini-3.6-flash`, with a retry in about 13 h. Case C still succeeded at
18:42:18Z, after that probe, so the limiter is not a simple exhausted counter. The exact cause of each per-case 429 is
undetermined, because the manifests truncate the reason.

About 9 generate requests were made by this experiment before and around the block: identity ×4, probes ×2,
smokes ×2, and case C. The rest of the daily quota was used earlier the same day.

I made no substitution with Groq or another key (ledger R4).

Gemini was also slow when it did answer. Probes with an 8-token prompt took 33–65 s, and the first smoke at the plan's
45 s timeout timed out. That is why ledger R1 raised the timeout for both models.

### Paired comparison

No comparable successful subset exists: Gemini succeeded on corrected/C only, and the local model failed on every
case. So there is no paired accuracy or speed comparison. The latency figures above are per model, not a matched
speed-up.

### Semantic review (Gemini corrected/C, the only accepted model proposal)

What checks out:

- The claimed target `EnvoyFilter/gateway-local-ratelimit` matches the candidate record in the same manifest.
- So do the field `token_bucket.tokens_per_fill` (150→70), the time 01:40 (before the 02:00 onset), the author, and
  the commit message.
- The mechanism claim (local rate-limit metrics, 429s, RL response flags) is consistent with the analyzer's claim.

What I could not check: the `--brief` manifest does not include the evidence records E4–E8, so their content was not
reviewed. Result: 1 reviewed in part, 0 found unsupported, evidence content not reviewed.

## Limitations

- Only 12 public synthetic cases, with team labels that are disclosed, not withheld.
- One-stage `attribute` without `--loop`. This is narrower than full agent operation.
- Timeout and outer limit were raised to 120 s / 300 s for both models after warm-ups (R1). Gemini ran without
  thinking (R2), so its quality may be understated against its default mode.
- Gemini quality is essentially unmeasured: a sample of 1.
- Local resource figures are a single RSS reading. There are no FLOPs or energy figures for either side.
- Optional work not run:
  - repeats and the `--loop` check: Gemini was blocked, so neither could be paired;
  - `run_eval.py --from-manifests`: `tools/score.py` applies the same `calibration.score` to the archived manifests.
- `analysis.json` has a known defect: its `label` field reads the wrong keys and shows null. Use
  `results.json` / `labels.yaml` for labels.
- The original CLI evidence directories (`artifacts/evidence/attribute-*-20261204T18*`) are left untracked. Their
  archived copies and SHA-256 sums are in this directory and `index.jsonl`.

## Next steps (not done here)

- Local: try a larger local instruct model (1.5B–3B), the dynamic-enum constraint on candidate and evidence IDs
  deferred in `localapparoach.md`, a compact context, and a repetition penalty. Each change needs its own predeclared
  run.
- Gemini: rerun the same 12 cases when quota resets, or on a paid tier.
- The tooling is reusable as is: `tools/run_schedule.sh`, `tools/score.py`.

## Evidence

- Index: `index.jsonl` (one row per run: command, settings, exit, wall time, original manifest path, archived SHA-256).
- Per-run archives: `local/<case>/`, `gemini/<case>/`, `rules/<case>/` (`manifest.json` and `cli-output.txt`).
- Scores: `results.json` (from `tools/score.py`, which uses `ops.application.calibration.score`).
- Per-case detail: `analysis.json`.
- Decisions and rulings: `ledger.md`.
- Identity responses: `identity/` (sanitized; no keys or headers).
- Local server log: `runtime/benchmark-2h/20261204T181722Z/llama-server.log` (gitignored runtime directory).

Commands:

```
python3 artifacts/evidence/benchmark-2h-20261204T181722Z/tools/run_case.py <local|gemini|rules> <smoke|attribute> [case]
bash artifacts/evidence/benchmark-2h-20261204T181722Z/tools/run_schedule.sh            # exit 0, 18:37:11Z-19:04:05Z
cd backend && .venv/bin/python ../artifacts/evidence/benchmark-2h-20261204T181722Z/tools/score.py   # exit 0
```
