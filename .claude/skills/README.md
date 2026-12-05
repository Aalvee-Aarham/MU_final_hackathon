# CHA-BAGAN skills: one canonical library

All repository skill bodies, references, scripts and templates live here. No second skill tree or discovery symlink is maintained. Skills guide development; runtime arithmetic, approvals, budgets and effects remain enforced in application code. Read [AGENTS.md](../../AGENTS.md) and [the handbook](../../docs/README.md) first. Generic examples never authorize real cluster/customer-data operations or override project/user/tool rules.

## Project workflow entry points

Load [chabagan-project](chabagan-project/SKILL.md), then only the relevant owners:

| Task | Project owner | Optional general references |
| --- | --- | --- |
| SLI/SLO, coverage, latency, impact | [chabagan-slo](chabagan-slo/SKILL.md) | [promql](promql/SKILL.md), [SLO rule files](sre-slo-burn-rate-rules/SKILL.md) |
| Telemetry/evidence/attribution | [chabagan-evidence](chabagan-evidence/SKILL.md) | [prometheus](prometheus/SKILL.md), [loki](loki/SKILL.md), [tempo](tempo/SKILL.md) |
| Runtime reasoning, tools, safeguards | [cha-bagan-guardrails](cha-bagan-guardrails/SKILL.md) | [agent development safety](agent-guardrail/SKILL.md) |
| Actions, approvals, Saga, recovery | [chabagan-remediation](chabagan-remediation/SKILL.md) | [safety etiquette](sre-safety-gates/SKILL.md), [action risk](sre-remediation-actions/SKILL.md) |
| PostgreSQL/outbox/worker/replicas | [chabagan-runtime](chabagan-runtime/SKILL.md) | [schema design](postgresql-table-design/SKILL.md), [async patterns](async-python-patterns/SKILL.md) |
| Operator UI and real API flows | [chabagan-operator-ui](chabagan-operator-ui/SKILL.md) | [webapp-testing](webapp-testing/SKILL.md) |
| Completion evidence | [verification-before-completion](verification-before-completion/SKILL.md) and [project gates](../../docs/development/testing.md) | [pytest patterns](python-testing-patterns/SKILL.md) |

The duplicate new agent skill was merged into the existing authored guardrail skill. Generic verification prose was consolidated into the existing completion skill and project testing guide; no unique project gate should be lost.

## Other focused helpers

- [test-driven-development](test-driven-development/SKILL.md), [systematic-debugging](systematic-debugging/SKILL.md): implement/reproduce carefully; use current project commands and don't run destructive gates blindly.
- [uv-package-manager](uv-package-manager/SKILL.md): lock/setup mechanics, not authorization to upgrade/install unrelated packages.
- [fastapi-templates](fastapi-templates/SKILL.md): reference only, not a replacement for the established ops/hexagonal/psycopg architecture.
- [sre-engineer](sre-engineer/SKILL.md): generic reliability concepts; corrected project SLO/effect workflows take precedence.
- [incident-runbook-templates](incident-runbook-templates/SKILL.md), [sre-postmortem-templates](sre-postmortem-templates/SKILL.md): evidence-led local runbooks/reviews, not raw cluster recovery authority.
- [skill-creator](skill-creator/SKILL.md), [find-skills](find-skills/SKILL.md): optional authoring/discovery. Model-trigger evaluation may consume quota and write harness files; inspect/authorize first. Do not install project procedures globally.

## Provenance and local changes

The table records imported origins, not independently reverified upstream byte equality. This library now includes reviewed local safety/resource/command corrections; see [local overrides](_licenses/LOCAL-OVERRIDES.md). Preserve original licence texts in [_licenses/](_licenses/) and per-skill LICENSE.txt files. Do not claim modified copies are unchanged upstream.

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


## Use and verify

See [skill usage](../../docs/development/skills.md) for routing and harness limitations. A skill being present, discoverable or passing a packaging check does not prove agent compliance or application readiness. Run from the checkout root:

    python3 .claude/skills/chabagan-project/scripts/validate_skills.py
    python3 scripts/check_docs.py

Tests and exact-path lint checks are in [testing](../../docs/development/testing.md). Historical results belong in evidence, not this index.
