# Project skills and routing

All skill bodies, scripts, templates, licences and optional references live in [`.claude/skills/`](../../.claude/skills/README.md). There is no second pack under docs or another discovery root. Requirements explain what must be true; skills describe reusable development procedure; runtime code enforces decisions; evidence records what actually ran.

## Load only what the task needs

1. Read [AGENTS.md](../../AGENTS.md), [source precedence](../project/sources.md), [architecture](../architecture/overview.md), [contracts](../architecture/contracts.md) and the assigned Rxx specs.
2. Load [chabagan-project](../../.claude/skills/chabagan-project/SKILL.md), then the relevant SLO, evidence, remediation, runtime or operator-UI owner. Model/tool/safety work uses the existing [cha-bagan-guardrails](../../.claude/skills/cha-bagan-guardrails/SKILL.md), not a duplicate agent skill.
3. Use the [catalog](../../.claude/skills/chabagan-project/references/workflows.json) to find inspected source/tests and selectively load generic helpers such as pytest, PromQL or browser tooling. Catalog associations are routing, not a passing coverage score.
4. Before completion load [verification-before-completion](../../.claude/skills/verification-before-completion/SKILL.md) and execute the applicable [project gates](testing.md). Use [the report template](../../.claude/skills/chabagan-project/templates/task-report.md) with commands/exit status, evidence and blocked layers.

Example: changing a recovery hold needs the remediation skill and R4/R5/R6/R11/R12; add runtime for persisted receipts/leases or operator-UI for the displayed state. Generic approval etiquette, SQL templates and Playwright mechanics do not replace exact digest, event/outbox, replay-clock or human-closure rules.

## One source, harness-specific loading

The user-selected canonical location is `.claude/skills/`. A tool's ability to read it is not proof of automatic discovery, triggering or behavioral quality. In an agent that does not natively discover this root, explicitly read the required SKILL.md files named above; do not silently copy the library, change global search paths or mutate project trust. No harness activation or global trust change is performed by this layout.

## Maintenance

Extend an existing owner before adding a skill. Keep bodies short and procedural, optional depth in references, deterministic helpers in scripts and output shapes in templates. Do not store credentials, case oracles, volatile provider choices, completed tasks or historical PASS counts in reusable instructions. Preserve vendor licences and record [local adaptations](../../.claude/skills/_licenses/LOCAL-OVERRIDES.md).

The old standalone agent procedure was merged into cha-bagan-guardrails. The redundant verification skill was collapsed into the existing completion discipline plus this handbook's testing guide. Structural, discovery and with-skill behavioral evaluation remain different gates; an application test pass establishes only its exercised application layer.

From the repository root:

    python3 .claude/skills/chabagan-project/scripts/validate_skills.py
    python3 -m unittest discover -s .claude/skills/chabagan-project/scripts -p 'test_*.py' -v
    python3 scripts/check_docs.py

The project validator reads a limited name/description frontmatter convention, checks library/catalog agreement, requirements, local paths and links. It is not a full YAML/security parser or application acceptance suite. The bundled skill-creator validator is a separate packaging check. See [testing](testing.md) for exact-path lint and negative-path documentation checks.
