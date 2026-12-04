# Ledger — plan: localapproach-2h-benchmark.md (benchmark-2h-20261204T181722Z)

Start: 2026-12-04T18:17:22Z (minute 0). Freeze: not declared (PROGRESS.md "Freeze: not declared"); development
method: user instructed execution in this session. Host: Intel i5-1135G7 (4 cores / 8 threads), 31 GiB RAM, no GPU.

## Task 1 — snapshot and preflight
- Snapshot: `snapshot-start.txt` (HEAD 7683376 on branch issue5 at start, tracked-diff and content hashes).
- Focused checks: `tests.txt` — 55 passed, exit 0.
- Config copy: runtime/benchmark-2h/20261204T181722Z/config (adapters.yaml already fixture + llm; copied unchanged);
  CHABAGAN_CONFIG points there in every child process.
- Ruling: the snapshot step was blocked once by an approval timeout; re-run after the user approved (no change).
- Ruling: user instructed mid-run "create a new branch 'slm', commit, push and merge to main" — this overrides the
  plan's "no commits or pushes". Branch slm = HEAD 7683376 + commit 2fa5cbc (plans, illustrative charts, this
  experiment directory as of 18:28Z); merged into main as 0f28dce in a separate worktree (backend suite on the merged
  tree: 490 passed, 21 skipped). The checkout used by the experiment did not change code (only branch name), so the
  content snapshot still holds. Cost if wrong: none for the measurements.
- Task 1: complete.

## Task 2 — local SmolLM2 (llama.cpp)
- llama.cpp b12992 `llama-b12992-bin-ubuntu-x64.tar.gz`, sha256 0c9bcead…639fe (verified against the GitHub asset
  digest), MIT licence. Model: HuggingFaceTB/SmolLM2-360M-Instruct-GGUF @ 593b5a2e, `smollm2-360m-instruct-q8_0.gguf`,
  sha256 48ab3034…50201 (matches the Hugging Face LFS oid), Apache-2.0. No conversion.
- Server: `llama-server -m … --alias smollm-local --host 127.0.0.1 --port 8081 -c 8192 -np 1 -t 4 --no-agent`;
  n_ctx_train 8192 (identity/local-v1-models.json), so -c 8192 is supported.
- Warm-up 1 (plan settings, 45 s): timeout at 45.0 s (prompt 2,792 tokens at ~178 tok/s, generation ~25 tok/s, 669
  tokens generated when cancelled). Unscored.
- Diagnostic warm-up 2 (timeout 150 s, prompt cached): 27.1 s, 768/768 output tokens, json_schema grammar honoured
  but the model looped invented candidates C1…C11 with mechanism names as evidence and was cut at max tokens →
  malformed JSON, rejected by the output layer. Unscored.
- Task 2: complete (model responds locally; quality finding recorded, not fixed).

## Task 3 — Gemini identity and smoke
- Requested `gemini-3.5-flash`. models.get: name models/gemini-3.5-flash, version "3.5-flash-05-2026", thinking true.
  Native generateContent response `modelVersion`: **gemini-3.6-flash**. OpenAI-compatible responses echo
  "gemini-3.5-flash" (not proof). Reported identity: Gemini 3.6 Flash, requested through the gemini-3.5-flash alias.
- Probes (8-token prompt): default thinking 37.6 s and empty content (thinking used the 32-token budget); effort none
  64.9 s, 1 token; effort low 32.8 s. The endpoint's latency is provider-side and large today.
- Smoke with plan settings (45 s, effort none): timeout at 45.5 s. Smoke with 120 s: ok, valid json_schema step,
  39.2 s, 2,556 in / 312 out tokens. Unscored.
- Ruling R1: model timeout 120 s and outer limit 300 s for BOTH models (plan: 45 s / 90 s) — the Gemini endpoint took
  33–65 s for an 8-token prompt, so 45 s would score provider queueing, not model output; the local model finishes
  inside 45 s either way. Same value for both; decided from warm-ups, not scored cases. Cost if wrong: results are
  not comparable with a 45 s budget; latency is reported as measured regardless.
- Ruling R2: Gemini reasoning_effort=none — the local model has no hidden thinking, and with thinking on, thinking
  tokens consume the shared 768-token output budget (probe: empty answer). Cost if wrong: Gemini quality may be
  understated against its default thinking mode.
- Ruling R3: response format json_schema for both (both accepted it in smoke); schema stated in the prompt for both.
- Task 3: complete.

## Task 4 — matched attribution runs
- Schedule started 18:37:11Z (minute 20) with `tools/run_schedule.sh` (R1–R3 settings; odd cases local first).
- Gemini blocked: case 1 (corrected/A) Gemini call returned HTTP 429 in 1.6 s; a single probe at ~18:41Z returned
  the full error: `generate_content_free_tier_requests, limit: 20, model: gemini-3.6-flash, description: Generate
  content requests per day limit exceeded on Free Tier ... retry in 13h18m` (identity/gemini-probe-*.json). This
  experiment made about 7 generate requests before that (identity, probes, smokes); the rest of the 20/day was used
  earlier today outside this experiment (unknown split). The same response confirms the resolved model is
  gemini-3.6-flash.
- Ruling R4: no substitution (no Groq or other Gemini key) — plan: deliver a partial/blocked comparison rather than
  substitute another system; the user authorised only the root .env GEMINI_API_KEY. The schedule keeps calling Gemini
  per case so each case records its own 429 outcome (instant, no quota left to consume); these are attempted,
  not completed, and the rules fallback that answers them is not credited to Gemini. Cost if wrong: Gemini quality
  remains unmeasured in this pilot; only its two warm-up smokes (one valid step) exist.
- Correction to the R4 note: case C's Gemini call SUCCEEDED at 18:42:18Z (after the 18:40:54Z daily-limit probe), so
  the limiter was not a simple exhausted counter. Final: 1 accepted Gemini result (C), 11 HTTP 429. "Completed" in
  report.md means the CLI ran to exit; a 429 case is attempted and failed for the primary model.
- Correction to R1's rationale: "the local model finishes inside 45 s either way" was wrong. In the schedule, local
  generations took 38.8–112.4 s (uncached prompts of 2–4.8k tokens on this CPU). With the plan's 45 s, most local
  attempts would have timed out instead of returning invalid JSON. The primary-model outcome (0/12) would be the
  same either way.
- Schedule finished 19:04:05Z (minute 47). 12/12 cases attempted for every model; no cutoff reached; 0 outer
  timeouts; `actions == []` in all 36 runs; context_digest identical for local and Gemini in 12/12 cases.
- Optional repeats and the `--loop` check were NOT run: Gemini was blocked, so neither could be paired.
- Task 4: complete.

## Task 5 — scoring and report
- `tools/score.py` → results.json (uses ops.application.calibration.score with labels.yaml; exit 0 after fixing the
  helper to skip "unknown" token values instead of crashing). `tools/analyze.py` → analysis.json. Its label field is
  null because the script reads the wrong label keys; a follow-up edit was not applied. Use results.json for labels.
- Local token counts and speeds were cross-checked against llama-server.log: 26 completions (2 warm-ups + 24
  scheduled); 25 logged timings, all with 768 output tokens.
- report.md written. Ruling R5: per the user's earlier instruction for this branch, the experiment directory (no
  binaries, models or runtime/, which is gitignored) is committed to `slm` and merged into main; the plan's "leave
  uncommitted" is overridden by that instruction. The original CLI evidence dirs stay untracked (duplicates of the
  archived copies).
- Task 5: complete.
