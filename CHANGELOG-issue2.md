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
