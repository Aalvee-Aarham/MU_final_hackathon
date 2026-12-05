# CHA-BAGAN documentation

Start here. This is the maintained handbook for the application, not the original hackathon task allocation. Requirements describe the target; code describes the implementation; only executed evidence establishes verification.

## Read by task

| Task | Read |
| --- | --- |
| Understand the project | [Overview](project/overview.md), [source precedence](project/sources.md), [limitations](project/limitations.md) |
| Run locally | [Setup](operations/setup.md), [configuration](operations/configuration.md), [operations](operations/runbook.md), [integrations/auth/chat](operations/integrations.md) |
| Understand the code | [Architecture](architecture/overview.md), [API/data contracts](architecture/contracts.md), [operator interface](architecture/operator-ui.md), [concurrency](architecture/concurrency.md), [caching](architecture/caching.md) |
| Understand a design choice | [D1–D24](architecture/decisions.md), [ADRs](architecture/adr/README.md), [system context](architecture/c4/context.md), [containers](architecture/c4/container.md) |
| Evaluate reasoning/design references | [Model evaluation](development/model-evaluation.md), [Cloud-OpsBench report](development/benchmarks/cloud-opsbench.md), [research provenance](development/research-notes.md) |
| Change the project | [Development workflow](development/contributing.md), [project skills](development/skills.md), [testing](development/testing.md) |
| Review a requirement | [R1–R17 index and source/test map](requirements/README.md), [scenario acceptance](requirements/scenarios.md) |
| Inspect collection/replay or recovery | [Telemetry](operations/telemetry.md), [simulated plant](architecture/simulated-plant.md) |
| Demonstrate or hand off | [Demo](operations/demo.md), [pitch script](operations/pitch-script.md), [pitch points](operations/pitch-points.md), [submission boundaries](operations/submission.md), [evidence guidance](development/testing.md#evidence-and-reporting) |
| Plan the business | [Business plan](business/README.md): market research, positioning, business model, go-to-market, commercialization roadmap, risks |

## Directory responsibilities

- `project/`: product scope, source provenance and known limits.
- `architecture/`: current boundaries/contracts, design decisions, ADRs and C4 diagrams.
- `requirements/`: all 17 acceptance specifications and test-only scenario oracles.
- `development/`: contributor procedure, skills, verification gates, model evaluation and benchmark reports.
- `operations/`: setup, configuration, telemetry, troubleshooting, demo and submission.
- `business/`: commercialization research and plans (planning only; no product change).
- `.claude/skills/` (outside docs): the sole canonical skill library; see [skill usage](development/skills.md).

## What does not belong here

Completed issue assignments, teammate-specific task splits, duplicate solution drafts, hour-by-hour schedules and old verification reports are not active documentation. Useful design intent belongs in an ADR; reusable procedure belongs in a skill; measured results belong under `artifacts/evidence/`. Removed tracked files remain recoverable from git history. The cleanup manifest is under `artifacts/evidence/docs-restructure/`.

The root `plan.md`, `MASTER_PROMPT.md`, strategy drafts and issue changelogs are historical development material, not current onboarding instructions. The root `PROGRESS.md` records historical execution, not a fresh test run. Do not modify immutable `reference/official/` to clean up links.

## Documentation checks

From the repository root:

    python3 scripts/check_docs.py
    python3 .claude/skills/chabagan-project/scripts/validate_skills.py

See [testing](development/testing.md) for negative-path tests and application gates. Structural checks do not prove runtime readiness, model behavior or contest compliance.

