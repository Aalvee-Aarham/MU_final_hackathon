# Agent skills for CHA-BAGAN Ops AI

These are the [Agent Skills](https://github.com/anthropics/skills) the coding agents used to build this
project. Claude Code loads every folder here that contains a `SKILL.md`. A skill's short description sits in
context all the time; the full body loads only when the task matches it.

Skills guide the **development agent**. They do not affect the **runtime agent**, whose guardrails are
enforced in code (`backend/src/ops/domain/guardrails.py`, `guards.py`, `application/execution.py`).
`cha-bagan-guardrails` connects the two: it tells any coding agent which files own each runtime guardrail
and which tests must keep passing.

## Guardrails (read these first)

| Skill | Scope | Source |
|---|---|---|
| **`cha-bagan-guardrails`** | Runtime LLM agent. Five layers: untrusted input → validated output → guard chain → re-check before effect → verification. Also budgets, kill switch, R11 approval, and the negative tests plus `cli fault-drill`. | **Written for this project** |
| `agent-guardrail` | The coding agent: no destructive commands without confirmation, no force pushes, no secrets, honest test reporting. | clements23/agent-guardrail-skill |
| `sre-safety-gates` | Operator conduct: diagnose read-only first, propose with risk and rollback, get explicit approval, verify, stop if worse. | kryptophonik/claude-sre |

## By build area

| Area | Skills |
|---|---|
| Observability (R13 three backends) | `prometheus`, `promql`, `loki`, `tempo` |
| SLO, error budget, incident domain | `sre-engineer`, `sre-slo-burn-rate-rules`, `sre-remediation-actions`, `incident-runbook-templates`, `sre-postmortem-templates` |
| Backend (FastAPI, outbox, Postgres) | `fastapi-templates`, `async-python-patterns`, `postgresql-table-design`, `uv-package-manager` |
| Quality discipline | `test-driven-development`, `python-testing-patterns`, `systematic-debugging`, `verification-before-completion` |
| Operator UI | `webapp-testing` (Playwright against the real endpoints) |
| Skill tooling | `skill-creator` (authoring and evaluating skills), `find-skills` (discovering more) |

## Provenance and licences

Third-party skills are copied unchanged from the commit listed. Before adding, each one was read and
scanned for hidden Unicode (tag, zero-width and bidi characters), network or exfiltration commands, and
bundled scripts. The only scripts are `skill-creator` (local eval runner that calls `claude -p`),
`webapp-testing` (localhost server launcher) and `systematic-debugging/find-polluter.sh` (runs tests one
at a time). Licence texts are in [`_licenses/`](_licenses/).

| Skill(s) | Repository @ commit | Licence |
|---|---|---|
| `webapp-testing`, `skill-creator` | anthropics/skills @ `c82f95b` | Apache-2.0 (`LICENSE.txt` in folder) |
| `prometheus`, `promql`, `loki`, `tempo` | grafana/skills @ `8fb72a5` | Apache-2.0 |
| `fastapi-templates`, `async-python-patterns`, `python-testing-patterns`, `uv-package-manager`, `postgresql-table-design`, `incident-runbook-templates` | wshobson/agents @ `e66c24f` | MIT |
| `test-driven-development`, `systematic-debugging`, `verification-before-completion` | obra/superpowers @ `22f0b46` | MIT |
| `sre-safety-gates`, `sre-slo-burn-rate-rules`, `sre-remediation-actions`, `sre-postmortem-templates` | kryptophonik/claude-sre @ `56e0066` | MIT |
| `sre-engineer` | jeffallan/claude-skills @ `e03fbee` | MIT |
| `agent-guardrail` | clements23/agent-guardrail-skill @ `318ffdb` | MIT |
| `find-skills` | vercel-labs/skills @ `71e158f` | MIT |
| `cha-bagan-guardrails` | this repository | project licence |

## Verifying the guardrails skill

The commands in `cha-bagan-guardrails/SKILL.md` were run on 2026-12-05 (from `backend/`):

- `uv run ruff check .` exited 0.
- `uv run pytest -q tests/unit/test_guardrails.py tests/unit/test_guards.py tests/architecture`: 69 passed.
- `uv run python -m ops.entrypoints.cli fault-drill`: every hostile model output was refused and 0 actions were executed.

The Postgres-backed acceptance tests and the chaos tests that the skill lists were not part of this run.
