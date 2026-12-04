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
