# Local setup

Run from the repository root. This is a synthetic local demo, not a production installation. Do not start, reset or stop an unrelated running environment.

## Prerequisites

- Bash on Linux or Windows Git Bash, Git, `uv`, Node/npm (the existing project setup targets Node 20+).
- Python compatible with [pyproject.toml](../../backend/pyproject.toml) and the checked-in `.python-version`; use `uv` rather than assuming a host interpreter.
- PostgreSQL server/client binaries (`initdb`, `pg_ctl`, `psql`) and the telemetry/LB binaries in `tools/bin/`.
- Pinned organizer inputs under `reference/official/`; see [source provenance](../project/sources.md).

Follow [infra/BINARIES.md](../../infra/BINARIES.md) for project-pinned binaries, checksums and native-platform instructions. Inspect the actual host; the old Windows laptop inventory is not a machine requirement. The checked-in telemetry Compose file uses host networking and is not a portable full-stack Compose deployment.

## Prepare

Do not overwrite an existing `.env`. On a fresh checkout only, copy `.env.example` to `.env` and configure server-side model access privately. `.env`, `.env.ollama` and the raw `env` file must never enter git, UI output or logs. The app's dotenv loader defaults to root `.env`, not the other filenames.

    (cd backend && uv sync --frozen)
    npm --prefix frontend ci

The frontend lockfile must exist for `npm ci`; inspect `frontend/package-lock.json` first. Dependency/network failures are setup blockers, not permission to substitute fake services.

## Start and inspect

`demo-up.sh` initializes/starts a user-owned local PostgreSQL cluster and creates the demo/test databases, applies pending migrations, starts the local stack and frontend. `LOAD_DATASET=I` also replaces demo telemetry series and loads an advanced replay. Use it only on an owned, disposable synthetic setup.

    LOAD_DATASET=I bash scripts/demo-up.sh
    curl -fsS http://127.0.0.1:8080/readyz
    curl -fsS http://127.0.0.1:8080/platform/status

UI default: `http://localhost:5173`. API via LB: `http://127.0.0.1:8080`. Startup can report missing optional binaries and continue; inspect component readiness and query actual backends rather than interpreting script completion as full readiness. Model availability is a separate gate.

`API1_PORT`, `API2_PORT`, `LB_PORT`, `UI_PORT` and `PGPORT` adjust the application-facing defaults. `demo-up.sh` sets the frontend proxy to the LB; manual `npm run dev` otherwise defaults to one API. See [configuration](configuration.md) and [telemetry](telemetry.md) for fixed backend ports and offsets.

## Stop or reset

Stop only the stack owned by this checkout; demo data is retained:

    bash scripts/demo-down.sh

Destructive: this drops/recreates the local demo database and loses its runs/history. It is not required for ordinary restarts or docs work:

    bash scripts/pg-local.sh reset

Do not use the demo database for destructive integration tests. See [testing](../development/testing.md) for disposable-DB gates and [runbook](runbook.md) for restart/rebuild diagnostics.
