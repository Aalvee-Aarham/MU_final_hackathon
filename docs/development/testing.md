# Testing, verification and evidence

Commands below run from the repository root unless they explicitly change directory. These are recipes, not records that the checks have passed. Inspect current files/manifests before reuse. Record stderr, exit status, failures, skips and observed outputs.

## 1. Documentation and skill gates

    python3 scripts/check_docs.py
    python3 -m unittest discover -s scripts/tests -p 'test_*.py' -v

These checks validate maintained links, required documents, route inventory and negative-path checker behavior. Historical evidence and immutable original source are outside the handbook-link scope.

### Skill-pack checks

    python3 .claude/skills/chabagan-project/scripts/validate_skills.py
    python3 -m unittest discover -s .claude/skills/chabagan-project/scripts -p 'test_*.py' -v
    (cd backend && uv run ruff check --config pyproject.toml ../.claude/skills/chabagan-project/scripts ../scripts/check_docs.py ../scripts/tests ../.claude/skills/skill-creator/scripts/quick_validate.py)
    (cd backend && uv run ruff format --check --config pyproject.toml ../.claude/skills/chabagan-project/scripts ../scripts/check_docs.py ../scripts/tests ../.claude/skills/skill-creator/scripts/quick_validate.py)

These gates prove only skill structure/validator behavior. They do not establish application readiness. Use the explicit backend formatter configuration even for files outside backend so working-directory discovery cannot alternate line-length/style rules. If running against an existing environment with `uv run --no-sync`, label it as such; it does not prove a successful fresh lockfile sync.

## 2. Focused offline application gates

`backend/tests/conftest.py` sets `CHABAGAN_NO_DOTENV=1` and forces rules reasoning. Keep database and stack-drill environment disabled for offline runs; never print an inherited database URL to inspect it.

    (cd backend && env -u DATABASE_URL -u CHAOS_STACK CHABAGAN_NO_DOTENV=1 CHABAGAN_REASONING=rules uv run pytest tests/unit tests/architecture tests/acceptance tests/replay tests/api -q)
    (cd backend && uv run ruff check .)
    (cd backend && uv run ruff format --check .)

For focused work, replace the test directories with actual affected catalog test paths relative to `backend/`. Add regressions when existing assertions do not cover the acceptance criterion. Existing formatting failures should be reported, not fixed with unrelated bulk formatting. Use `uv sync --frozen` to prepare the locked backend if needed; report missing dependencies/network honestly.

Frontend changes:

    npm --prefix frontend run typecheck
    npm --prefix frontend run build

Build/typecheck do not exercise browser behavior. Start the authorized local demo and verify real requests, state, history and one negative path using a browser.

## 3. PostgreSQL integration — destructive test setup

`backend/tests/integration/test_postgres_store.py` truncates tables. First create/select an explicitly disposable test database, verify the target privately, and arrange credentials without exposing them in chat, logs or shell history. Do not use the demo/history database. Set `DATABASE_URL` securely in that test process before running:

    (cd backend && CHABAGAN_NO_DOTENV=1 uv run pytest tests/integration tests/replay -q)

Check that PostgreSQL tests actually ran rather than skipped. Preserve command/event/receipt evidence. A memory-store pass is not persistent DB coverage. Migrations remain under coordinator control.

## 4. Real telemetry contract — local synthetic stack only

Inspect `scripts/demo-up.sh`, `scripts/stack-up.sh`, `infra/otel/load-dataset.sh`, `infra/BINARIES.md` and current endpoint config before starting. The dataset loader deletes prior demo series and restarts Prometheus. Confirm isolated local targets, an approved demo database and required binaries first. The application README documents startup:

    LOAD_DATASET=I bash scripts/demo-up.sh
    (cd backend && CHABAGAN_NO_DOTENV=1 uv run pytest tests/contract/test_live_contract.py -q)

The contract expects `advanced/I` loaded, with all three backends ready. If a stack is already running but contains another dataset, reload only after confirming its data can be replaced. Assert actual Prometheus/Loki/Tempo query results, coverage differences and receiver behavior. Backfill alone is not R7 receiver proof; a skipped contract is BLOCKED live coverage. Trace sampling/readiness may require waiting for actual searchable results, not arbitrary assumptions.

## 5. Model guardrails and genuine runtime reasoning

Offline validator path (no genuine-model claim):

    (cd backend && env -u DATABASE_URL CHABAGAN_NO_DOTENV=1 CHABAGAN_REASONING=rules uv run python -m ops.entrypoints.cli fault-drill)

Separate real-model gates, only with authorized server-side provider configuration and quota:

    (cd backend && uv run python -m ops.entrypoints.cli llm-smoke --adapter llm)
    (cd backend && uv run python -m ops.entrypoints.cli attribute corrected/A --adapter llm --loop --brief)

Do not dump environment files. Do not inherit offline overrides when expecting normal provider configuration; check settings by safe nonsecret indicators. Inspect actual adapter provenance, validated output, evidence resolution, tool trajectory, duration and usage (unknown if unreported). Rules fallback is not a real-model PASS. A smoke step does not prove every loop/human checkpoint.

## 6. Scoped chaos and final readiness

Read each drill before enabling it; it can kill APIs/Collector or mutate synthetic state. Require local synthetic targets, a disposable test database for any DB tests and explicit ownership of the processes being stopped. Never aim these tests at an active unrelated demo or a real environment.

    (cd backend && CHAOS_STACK=1 CHABAGAN_NO_DOTENV=1 uv run pytest tests/chaos -q)

Inspect exact skip reasons and the recorded drill manifests. Verify active LB removal, surviving API/history, one logical effect, recovered worker lease, model/Collector degraded mode, alert fire/clear and persisted receipts. Offline/in-process injection is not measured multi-process failover.

Before release, cover all R1–R17, corrected A–H, advanced I–Q, agentic faults and all ten variants per `docs/requirements/scenarios.md`, plus browser flows and public-label calibration. Run organizer fixture checks separately and label their limited purpose. Record actual commands, fixture/code revisions, denominators, failures/skips and evidence; never repeat prior PASS counts as fresh results. The team leader must confirm the rulebook/freeze and handle submission; this reference authorizes neither submission nor work after freeze.

## Evidence and reporting

For each executed run record code revision/dirty scope, source revision/hash, configuration/adapters, UTC/BST timestamps, exact commands/working directories/exit status, expected/observed results, failures/skips and resolvable event/query/trace/effect IDs. Preserve sanitized results under `artifacts/evidence/<run-id>/`. Do not replace an earlier manifest to conceal a failure or call a historical count current.

Label measured infrastructure, synthetic target effects, assumptions, proposals and not-tested layers separately. A script, fixture checker, screenshot, model smoke or memory-port test proves only its own layer. Distinguish independent review from a builder's self-check. Use [the handoff template](../../.claude/skills/chabagan-project/templates/task-report.md), [model evaluation](model-evaluation.md) and [scenario acceptance](../requirements/scenarios.md).

Documentation-only checks do not require destructive services or provider quota. For safe offline regressions, keep evidence outside historical run directories with `EVIDENCE_DIR` where supported; inspect other suites for fixed evidence output paths before running. Preserve unrelated/concurrent work and never erase its artifacts after a test.
