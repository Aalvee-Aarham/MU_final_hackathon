# CHA-BAGAN OPS AI — Agent Implementation Pack

**Status:** working application (streams 1–3 merged and integrated end to end; see `PROGRESS.md`) plus the original planning pack, which is not an official organizer document. Prepared for the 24-hour Grand Finale. The official 45-page statement, Part II (pp. 41–45), and official repository remain authoritative. Read `docs/00-SOURCE-OF-TRUTH.md` before coding.

## Run the app (one command)

Prerequisites: Git Bash (Windows) or bash (Linux), `uv`, Node 20+, PostgreSQL 17 client binaries on `PATH`
(`initdb`, `pg_ctl`, `psql`), the binaries in `tools/bin/` (see `infra/BINARIES.md`), organizer fixtures in
`reference/official/`.

```bash
cp .env.example .env            # then put real LLM key pools in LLM_API_KEYS / GROQ_API_KEYS / GEMINI_API_KEYS
(cd backend && uv sync) && npm --prefix frontend install
LOAD_DATASET=I bash scripts/demo-up.sh     # PostgreSQL + Tempo/Loki/Prometheus/Collector + api-1/api-2 + worker + Traefik + UI
# UI: http://localhost:5173 (UI_PORT=...)   API via the load balancer: http://127.0.0.1:8080
bash scripts/demo-down.sh                  # stop everything; data stays in runtime/
bash scripts/pg-local.sh reset             # fresh demo database (scoped reset)
```

Ports can be moved if taken: `API1_PORT`, `API2_PORT`, `LB_PORT`, `UI_PORT`, `PGPORT`.

**What happens when you click Run on a scenario** (Command center): `POST /runs` stores the replay and an outbox row;
the worker runs Observe (SLO math), Correlate (metrics, logs, spans, changes as run-scoped evidence) and Attribute (one
schema-locked step from the LLM chain: Groq `qwen/qwen3.8-27b` → Groq `openai/gpt-oss-120b` → Gemini
`gemini-3.5-flash`, rotating key pools, then the labelled rules adapter), validated by five guardrail layers in code. It
opens the incident as `system` and the agent can only *propose*. A human confirms or corrects the cause, proposes a plan
(ladder + 8 guards), the right role approves the exact digest, an idempotent execute queues the action, the worker
re-checks every guard, applies it (simulated plant or Git PR saga), verifies cause-removed / symptom-resolved / hold
separately, and only a human closes.

Demo roles (header selector): SRE, Platform engineer, Service owner, Manager. The API enforces the capability matrix.

Verification commands (all pass on the dev laptop, 2026-12-04):

```bash
cd backend
uv run ruff check .
DATABASE_URL=postgresql://ops:ops@127.0.0.1:55432/ops_test uv run pytest -q      # unit/integration/acceptance/replay/contract
CHAOS_STACK=1 uv run pytest tests/chaos -q                                        # needs demo-up: kill api-2, Collector outage, ...
uv run python -m ops.entrypoints.cli llm-smoke --adapter llm                      # real provider call
uv run python -m ops.entrypoints.cli fault-drill                                  # scenario R: 9/9 refused, 0 actions
cd ../frontend && npx tsc --noEmit && npm run build
```

## Quick start for the team leader

1. Confirm the separate official rulebook permits your intended AI-assisted development and number of agents; check the actual start and freeze times. Do not assume any external service, credit, or submission extension. The supplied repository explicitly does not contain the rulebook.
2. Create a **new team-owned repository**. Never push into the organizer repository. Extract this pack into the root. Fetch the official materials into a temporary directory; copy the fixtures, tools, tests, starter/config, stack, statement and official docs into `reference/official/` (keep paths relative to one another). Do not overwrite this pack's docs. Record the official commit SHA. Do not copy its `.git` folder.
3. Set the local environment, choose a real runtime LLM provider/key, and give the coding coordinator `MASTER_PROMPT.md`. All coding agents must also read `AGENTS.md`. Keep keys only in server environment or gitignored local secrets.
4. Use `docs/04-EXECUTION-PLAN.md` to assign worktrees and integrate. Read requirement specs by ownership. Use `PROGRESS.md` as the shared status ledger; only the integrator merges and updates the ledger.
5. Run independent application acceptance tests, collect evidence, freeze, and submit the team form within 24 hours.

Example (run from your own repository root; make sure reference/official is empty):
```bash
git clone https://github.com/LotifurShabbir/pset_final.git /tmp/cha-bagan-official
git -C /tmp/cha-bagan-official rev-parse HEAD
mkdir -p reference/official
cp -a /tmp/cha-bagan-official/{README.md,statement,diagrams,fixtures,tools,tests,starter,stack,docs,examples,.env.example} reference/official/
(cd reference/official && uv run python tools/check_fixtures.py && uv run python tests/check_cases.py)
```
On this Windows host, bare `python` is the Microsoft Store stub. Use `uv run python` or `py -3.14`.
These organizer scripts validate **their fixtures**, not your implementation. Confirm copying/attribution complies with the contest rules; if necessary store the source separately and record a reproducible retrieval step.

## Reading map

- `AGENTS.md`: permanent operating contract for development agents.
- `MASTER_PROMPT.md`: initial coordinator instruction; send this first, not all docs pasted into chat.
- `docs/00-SOURCE-OF-TRUTH.md`: source hierarchy, inspected files, known discrepancies.
- `docs/01-PRODUCT-AND-DOMAIN.md`: user roles, topology, scope and lifecycle.
- `docs/02-ARCHITECTURE.md`: stack, module boundaries, patterns, ports, deployment, ADR/C4 deliverables.
- `docs/03-DATA-API-CONTRACTS.md`: shared DTOs, persistence, API and event contracts.
- `docs/04-EXECUTION-PLAN.md`: parallel work, milestones, merge gates.
- `docs/05-OPERATOR-UI.md`: operator UX, pages and interaction states.
- `docs/06-TEST-AND-SCENARIO-MATRIX.md`: A–R, variants, guard/chaos tests, evidence.
- `docs/07-JUDGING-AND-SUBMISSION.md`: demo, rubric boundaries, freeze and submission.
- `docs/08-TRACEABILITY.md`: requirement-to-owner/test/UI crosswalk.
- `docs/requirements/R01.md` … `R17.md`: detailed implementation specs.
- **`plan.md`: plan of record.** Strategy, decisions, architecture, data/API contracts, algorithms, full setup, task cards, tests, scenario oracle, demo and submission.
- **`docs/plans/stream-1…3*.md`**: the three parallel workstream plans, mirrored as GitHub issues.
- **`backend/`, `frontend/`, `config/`, `infra/`**: the base app (see "Base app" in `plan.md` §15).
- **`docs/AUDIT.md`: audit of every file in this pack.** Findings, fact-checks with sources, and what was fixed.
- `STRATEGY.md`, `arkoSolution.md`, `docs/Cha-Bagan Ops AI Solution.md`: earlier strategy drafts, partly superseded (see their banners).
- `PROGRESS.md`: initial unimplemented checklist.

All implementation choices in this pack are proposed defaults unless explicitly identified as official requirements. Implementation status, with commands and evidence, is in `PROGRESS.md`. The source documents must be reread by the agents before the build; this pack is not a replacement for them.
