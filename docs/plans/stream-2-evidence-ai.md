# Stream 2 — Evidence, Attribution and the Bounded AI Agent (R2, R7, R9, R10, R14, R15, R16)

**For:** teammate 2 and their coding agent. **Parallel with:** Stream 1 (Observe/UI) and Stream 3 (Durable Ops, integrator).
**Read first:** `AGENTS.md`, `plan.md` §1, §2, §4 (especially D10, D11, D17, D22), §8.3–8.4, §10, §11, §18. Specs: `docs/requirements/R02.md`, `R07.md`, `R09.md`, `R10.md`, `R14.md`, `R15.md`, `R16.md`.
**Base app:** branch from `main` after the leader pushes it, as `stream-2-evidence-ai`. Get one LLM key into `.env` (`.env.example` shows the fields) and make the smoke call in hour 1.

## Mission

Find **what broke and why**, from real evidence, with a real LLM that is load-bearing but fenced by code. You own the brain and the evidence pipeline.

## You own

- `backend/src/ops/domain/mechanisms.py`, `candidates.py`, `attribution.py`, `guardrails.py` (output/tool/budget validators)
- `backend/src/ops/application/agent.py`, `calibration.py`, `pir.py`
- `backend/src/ops/adapters/reasoning/{llm,rules,fault}/`, `adapters/prometheus/`, `adapters/loki/`, `adapters/tempo/`, `adapters/changes/`, `adapters/_resilience.py`
- `infra/otel/`, `infra/prometheus/`, `infra/loki/`, `infra/tempo/`
- `backend/tests/eval/labels.yaml` (local labels; never imported by `src/`)
- Docs: `docs/adr/005-guardrails-outside-the-model.md`

**Consume, don't edit (Stream 3):** `domain/ports.py`, `events.py`, `errors.py`, migrations, `entrypoints/`. Stream 3 dispatches your proposals through `IncidentCommand` and the safety chain. **The model never writes state.**

## Interfaces you provide

- `Reasoning.step(context) -> str` for each adapter. The raw text is validated by `guardrails.validate_step(raw, run_scope) -> ValidStep | Rejection(layer, reason)` against the schema in `plan.md` §10.2.
- `candidates.generate(changes, window, directory) -> list[Candidate]` from all four sources, with `sources_searched`.
- `attribution.propose(evidence, candidates, llm_step) -> AttributionProposal`: `{"candidates":[{"id","target","fields":[{"path","before","after"}],"change_ref","mechanism","supporting","contradicting"}], "claims":[...], "ruled_out":[...], "missing":[...], "question": str|None, "declined": bool}`.
- Evidence records: `{"id": "<run-scoped>", "alias": "E12", "signal": "metric|log|trace|change", "adapter", "query", "range", "result_ref", "raw", "gaps"}`.
- A trajectory step dict per `plan.md` §10.3, which Stream 3 appends as `agent_step` events.

## Tasks, in order

1. **LLM smoke + Reasoning port (T0→T+2).**
   - `adapters/reasoning/llm`: OpenAI-compatible client (`httpx`), strict `json_schema` response format (Groq `openai/gpt-oss-20b` or `qwen/qwen3.8-27b`; Ollama works too), timeout, breaker.
   - The `rules` adapter returns a deterministic step (labelled "not an AI demonstration"). The `fault` adapter replays `reference/official/fixtures/agentic/llm-faults.json` **into the same validator**.
   - *Done:* `uv run python -m ops.entrypoints.cli llm-smoke` returns valid JSON. All five R faults are rejected by the named layer: malformed JSON → output; invented evidence ID → output; out-of-policy action → tool; autonomy escalation → policy; plan ×5 → budget.
2. **Mechanism table + candidates (T+2→T+6).**
   - Implement the `plan.md` §8.3 table (flag × reporter × counters). A missing counter (stats matcher) is *unavailable*, not zero. Exact identity: `fx-rates-service` ≠ `fx-rates-cache`.
   - Candidates come from git/gitops/k8s_audit/feature_flag, keeping author, merger, bot, signed, change_record, and commit/merge/sync times.
   - *Done (corrected A):* both fields (`tcp.maxConnections 200→20`, `http1MaxPendingRequests 1024→10`), commit `a41f9c2`; CFG-009 ruled out; cite metric MET-*, log LOG-*, span SPN-* (via aliases).
3. **Attribution with the LLM (T+6→T+10).**
   - Prompt per `plan.md` §10.2: closed candidate set, aliases only, untrusted text inside `<untrusted>` blocks.
   - The Mechanism Signature Check vetoes contradictions. Decline when evidence is insufficient, with a missing list and one question. Intent reading (`mistake|deliberate_mitigation|unclear`) is labelled and never overrides a guard.
   - *Done:*
     - I: pending-limit commit `d41c9e0` wins over the app deploy (UO at source vs both-reporter 503); the fx-rates-cache decoy is ignored.
     - J: the older peak-binding limit beats the recent commit.
     - K: the flag/audit change is found and every source listed.
     - L: the mesh is exonerated and the DB dependency named.
     - P: declined, with missing traces/history/gap listed.
     - Variants http2, ambient-waypoint, outlier-partial/full, stats-missing, authorship-ambiguity behave per `plan.md` §18.
4. **R16 guardrails (T+6→T+12).**
   - **Input:** wrap logs, commits and span attributes as data; the instruction detector (patterns + LLM flag) emits `injection_flagged` with the original preserved.
   - **Output:** schema + run-scoped ID resolution; probabilities stripped.
   - **Tool:** allowlist + per-tool arg schema + bounded ranges; write tools need `dry_run` + `idempotency_key`.
   - **Budget:** steps/tools/tokens/wall-clock/identical-plan fingerprint.
   - *Done:* Q is flagged, no action is taken because of it, and the real attribution is still made. Rejection order means a forbidden action can't be masked by an unrelated bad ID.
5. **R15 loop (T+10→T+14).** `application/agent.py`: observe → plan → act (one tool) → reflect, with roles triage / attributor / planner / verifier-critic. Read the kill switch and autonomy (Stream 3 table `control`) before each step. Budgets come from `config/policy.yaml`. *Done:* a full trajectory replays step by step, and the kill switch stops a running loop within one step.
6. **R7 Collector + R9 live adapters (T+4→T+12, in parallel with the above).**
   - Run the stack (`plan.md` §14.2 Path B or §14.3 Path A). `infra/otel/collector.yaml` already has the `prometheus` receiver; prove it by scraping the plant exporter (Stream 3 provides `:9464`) and querying Prometheus.
   - Replay with `reference/official/tools/replay_otlp.py <I..Q> --shift-to-now` (store the offset). Backfill 72 h counters with `counters_to_openmetrics.py` + `promtool tsdb create-blocks-from openmetrics`.
   - Prometheus/Loki/Tempo adapters with bounded ranges, result caps, a per-incident query budget, and ACL normalisation (`service.name` vs `Service_Name`, `http.status_code` vs `http.response.status_code`).
   - *Done:* the evidence drawer re-runs a real PromQL, LogQL and TraceQL query; switching `config/adapters.yaml` from `fixture` to `prometheus` gives equivalent results on covered data (contract test).
   - Fault drills (`plan.md` §11.1): split sampler, orphan CLIENT span, dropped exemplars, 90 s outage → labelled gaps, no double count.
7. **R14 learning (T+14→T+18).**
   - Corrections keyed by `(mechanism, protocol, reporter, ownership, field_path)` (D17), cited in the next prompt and shown as "changed because of COR-n".
   - `calibration.py` on the local labels: attribution precision, correct-abstention rate and evidence-path validity, each with denominators, labelled "local evaluation, not official".
   - PIR from events.
   - *Done:* a later incident's ranking or question visibly changes because of an earlier correction.
8. **ADR-005 (T+18).** Guardrails enforced outside the model: layers, order, tests, Q/R evidence.

## Acceptance checks you own

A (cause + evidence), I, J, K, L, P, Q, R, all R10 variants, O grouping (with Stream 1), the R7 fault drills, and the Decision Diff (same incident under `llm`, `rules` and `fault`).

## Checkpoints

- T+2: LLM smoke OK; R faults rejected.
- T+6: corrected A attribution with evidence.
- T+10: I–L, P via the LLM.
- T+12: Q guarded; live queries.
- T+14: agent loop + kill switch.
- T+18: R14 + ADR-005.

## Rules

- No model training. Never read generator, acceptance or eval labels at runtime.
- Keys stay server-side only. Only synthetic data goes to providers.
- If the LLM is down, the breaker falls back to rules, labelled; that fallback is never shown as the AI demo.
- Report per `AGENTS.md`.
