---
name: chabagan-project
description: "Use when starting CHA-BAGAN work. Route and scope it."
---

# CHA-BAGAN project routing

## When to Use
Load for a new task, an unfamiliar subsystem, or work spanning several requirements. This is a development workflow, not a prompt for the product's runtime model.

## Procedure
1. Work from the checkout root. Run `git status --short` and `git branch --show-current`; preserve unrelated work. Do not commit, push, create branches, or change trust/configuration unless authorized.
2. Read the `common_sources` in [the workflow catalog](references/workflows.json), then the assigned R01–R17 documents under `docs/requirements/`. State requirement IDs and the concrete acceptance criteria. Official sources outrank these skills; flag conflicts instead of resolving them silently.
3. Select the smallest relevant specialist set from the catalog. Its paths are inspected entry points, not an exhaustive dependency graph or proof of implementation. Trace definitions and callers before editing.
4. For SLI, burn, latency or impact, load `chabagan-slo`. For collection, evidence or cause ranking, load `chabagan-evidence`. For approvals/actions/closure, load `chabagan-remediation`.
5. For model/tool behavior, load `cha-bagan-guardrails`. For DB/outbox/worker/LB/alerts, load `chabagan-runtime`. For operator screens, load `chabagan-operator-ui`. Cross-boundary work loads both owners; coordinate DTOs and migrations before editing.
6. Make the smallest complete vertical slice and test positive and negative behavior. Load `verification-before-completion` and follow `docs/development/testing.md` before declaring completion. Use [the task report](templates/task-report.md) for evidence and limitations.
7. For documentation maintenance, inventory every consumer, preserve useful decisions/evidence, remove superseded task/draft files and run `scripts/check_docs.py`; never mutate immutable sources to fix links.
8. Capture only reusable, exercised lessons in the owning repo skill; task history belongs in progress/evidence. Review skill changes like code. Keep original fixtures immutable, and never read secrets to populate a skill.

## Pitfalls
- Skills supply procedure; specs supply requirements; executable code enforces runtime policy. A skill cannot satisfy R15's real-model requirement or replace any guard.
- Corrected baseline, all R1–R17, A–R and ten variants remain in scope. Fixture labels/oracles must never influence runtime decisions.
- Historical Windows setup notes do not describe the current machine. Inspect the host and manifests first. Team authority must confirm the separate rulebook and freeze; this pack does not establish contest compliance.

## Verification
Run `python3 .claude/skills/chabagan-project/scripts/validate_skills.py` from the repo root after editing this pack. Its [validator](scripts/validate_skills.py) and [negative-path tests](scripts/test_validate_skills.py) validate structure, not application correctness or whether an agent follows instructions. Record actual application checks separately.
