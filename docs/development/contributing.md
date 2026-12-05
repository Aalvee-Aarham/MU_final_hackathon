# Development workflow

Read [AGENTS.md](../../AGENTS.md), [source precedence](../project/sources.md), [architecture](../architecture/overview.md), [contracts](../architecture/contracts.md) and the assigned requirement specs before editing. Use [project skills](../../.claude/skills/README.md) as task procedures, not replacements for those inputs.

## Before changing anything

1. Run `git status --short` and `git branch --show-current`; preserve unrelated user work. Do not create branches, commit, push, submit forms or change global configuration unless authorized.
2. State requirement IDs and concrete acceptance criteria. Locate actual definitions/callers, manifests and test setup. Historical task ownership and old stream/issue assignments do not define today's work.
3. Load `chabagan-project` and the smallest relevant specialist set. Contract/migration changes need the coordinator's agreement before cross-boundary edits.
4. Use only synthetic local targets. Never edit organizer fixtures/answers, expose environment/credential files, give the runtime model a shell, or move safety decisions into prompts.

## Implement and verify

- Make the smallest complete vertical slice, with regression tests for the positive path and the denied/error/boundary path. Preserve provenance, prior decisions and explicit missing data.
- Keep domain code framework-free; wire I/O through typed ports/adapters. UI calls real endpoints and the server enforces capabilities independently.
- Dry-run, idempotency, exact approvals and pre-effect policy rechecks remain mandatory. Action success is not verification; closure remains human.
- Follow [testing](testing.md). A skipped database/live/model/browser/chaos gate is unverified coverage, even when the surrounding process exits zero.
- Read back external effects/events/receipts before claiming success. Record command, working directory, exit status and actual evidence. Never weaken a test or invent provider/telemetry output.

## Documentation maintenance

`docs/README.md` is the handbook index. Requirements state acceptance, architecture/ADRs explain design, operations give executable procedures and skills capture reusable development practice. Historical issue reports belong in evidence; completed task lists do not remain active docs. The project router defines classification, relocation and negative-path checks; no separate overlapping documentation skill is needed.

When moving/deleting a document, inspect references in root entrypoints, other docs, skill catalogs, test messages and tooling. Preserve unique decisions/operational knowledge before deletion; keep official sources immutable. Update links rather than leaving redirect stubs or a second archive tree inside docs. Then run:

    python3 scripts/check_docs.py
    python3 .claude/skills/chabagan-project/scripts/validate_skills.py

## Handoff

Use [the task report](../../.claude/skills/chabagan-project/templates/task-report.md): requirement IDs, changed paths, actual commands/results, evidence location, measured/simulated/not-tested labels, known gaps and an exact recovery step. `PROGRESS.md` is historical evidence; a new PASS needs a new executed run. Team authority alone confirms rulebook, freeze, repository/submission access. Do not assert contest compliance or perform development after a confirmed freeze.
