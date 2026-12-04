# Native binaries (plan.md §14.2 Path B)

Downloaded into `tools/bin/` (gitignored); the archive and its checksum file stay in `tools/dl/` (gitignored).
Every row is verified against the release's own `sha256sums.txt` before use. Add a row for each new binary.

| Component | Version | Asset | SHA256 (archive) | Verified | Extracted |
|---|---|---|---|---|---|
| Prometheus + promtool | 2.54.1 (D4) | https://github.com/prometheus/prometheus/releases/download/v2.54.1/prometheus-2.54.1.windows-amd64.zip | `f94b88724a6deaab5a3c3b9f93baba655e93607f5319477bfede05bbf86d192c` | 2026-12-04, matches `sha256sums.txt` | `tools/bin/prometheus.exe`, `tools/bin/promtool.exe` |

| otelcol-contrib | 0.111.0 | https://github.com/open-telemetry/opentelemetry-collector-releases/releases/download/v0.111.0/otelcol-contrib_0.111.0_windows_amd64.tar.gz | `4767c61a93f96f781e138632616aed21edbc9081fe1aabb6411dfd7320696a25` | 2026-12-04, matches the release checksums file | `tools/bin/otelcol-contrib.exe` |
| Loki | 3.2.0 | https://github.com/grafana/loki/releases/download/v3.2.0/loki-windows-amd64.exe.zip | `04996a52c59e186e2535847c38a5dfede7ec4c14f3289d10439922a9a5f8e6cb` | 2026-12-04, matches `SHA256SUMS` | `tools/bin/loki.exe` |
| Tempo | 2.6.0 | https://github.com/grafana/tempo/releases/download/v2.6.0/tempo_2.6.0_windows_amd64.tar.gz | `bbea3a37e8523eb2376edff56465e3f79428702ca53577c776af0a4e8643d31f` | 2026-12-04, matches `SHA256SUMS` | `tools/bin/tempo.exe` |
| Traefik | 3.1.6 | https://github.com/traefik/traefik/releases/download/v3.1.6/traefik_v3.1.6_windows_amd64.zip | `611b36ccd8a83e37bc54928247db39ce74c588afe8a1921c693adb3759f4189e` | 2026-12-04, matches the release checksums file | `tools/bin/traefik.exe` |

All five components ran natively on the Windows dev laptop on 2026-12-04 through `scripts/stack-up.sh` (Git Bash).

Re-download and verify (Git Bash):

```bash
mkdir -p tools/dl/prometheus tools/bin && cd tools/dl/prometheus
curl -sSLfO https://github.com/prometheus/prometheus/releases/download/v2.54.1/prometheus-2.54.1.windows-amd64.zip
curl -sSLfO https://github.com/prometheus/prometheus/releases/download/v2.54.1/sha256sums.txt
grep " prometheus-2.54.1.windows-amd64.zip$" sha256sums.txt | sha256sum -c -
unzip -o -j prometheus-2.54.1.windows-amd64.zip "*/promtool.exe" "*/prometheus.exe" -d ../../bin
```

`uv run pytest tests/unit/test_counters.py` then runs `promtool check rules` on the exported SLO rules.

## Local PostgreSQL without admin rights

The `postgresql-x64-17` Windows service needs an elevated shell to start (plan.md §14.2 step 1). For development
without admin rights, a user-owned cluster works the same way (data in `runtime/pgdata`, gitignored):

```bash
initdb -D runtime/pgdata -U chabagan -A scram-sha-256 --pwprompt -E UTF8      # password: see .env.example
postgres -D runtime/pgdata -p 5433 -c listen_addresses=127.0.0.1              # keep running
createdb -h 127.0.0.1 -p 5433 -U chabagan chabagan
psql -h 127.0.0.1 -p 5433 -U chabagan -d chabagan -f backend/migrations/001_init.sql
export DATABASE_URL=postgresql://chabagan:change-me@127.0.0.1:5433/chabagan
```

## Path B on Linux (Stream 3B scripts)

`plan.md` §14.5 describes Path B for Windows (`.ps1`). This branch was built on a Linux host, so it ships `scripts/*.sh` twins with the same names and behaviour:

- PIDs are written to `runtime/pids.json`.
- Logs go to `runtime/logs/<name>.log`.
- A missing binary prints a `BLOCKED:` line and is skipped. It is never reported as running.

The binaries live in `tools/bin/`, which git ignores. Download each one from its official release page and check the published checksum.

| `tools/bin/` name | Project | Source | Used for |
|---|---|---|---|
| `otelcol-contrib` | OpenTelemetry Collector Contrib | github.com/open-telemetry/opentelemetry-collector-releases/releases | R7/R13 telemetry in, plant scrape |
| `prometheus` | Prometheus 2.54.1 (as above; Linux asset) | github.com/prometheus/prometheus/releases | metrics, SLI queries |
| `tempo` | Grafana Tempo | github.com/grafana/tempo/releases | traces |
| `loki` | Grafana Loki | github.com/grafana/loki/releases (rename `loki-linux-amd64`) | logs |
| `traefik` | Traefik v3 | github.com/traefik/traefik/releases | R17 active health-checked LB |
| — (system) | PostgreSQL 17 | distribution package | shared store (`DATABASE_URL`) |
| — (system) | git ≥ 2.40 | distribution package | R11 PR saga (local bare repo) |

### Status on the Windows dev laptop (2026-12-04, after the binaries above)

All present. `bash scripts/demo-up.sh` starts PostgreSQL (`scripts/pg-local.sh`, data in `runtime/pgdata-demo`, port
55432, no admin rights), the five binaries, api-1/api-2, the worker and the UI. `CHAOS_STACK=1 uv run pytest
tests/chaos` passes (9 drills) and `tests/contract` passes with scenario I loaded.

### Status on the Linux build host (2026-12-04, Stream 3B)

| Component | Present | Consequence |
|---|---|---|
| git 2.53 | yes | the PR saga runs against a real repository in tests |
| PostgreSQL | no | `tests/integration/test_postgres_store.py` is skipped (BLOCKED) |
| Docker daemon | no | Path A (`infra/compose.override.yml`, HAProxy) was not written, because it can't be tested here |
| Traefik, otelcol-contrib, Prometheus, Tempo, Loki | no | `tests/chaos/test_stack.py` is skipped (BLOCKED); `/platform/status` reports the telemetry exporter as degraded |

### Recovery (run once the binaries and PostgreSQL exist)

```bash
export DATABASE_URL=postgresql://ops:ops@127.0.0.1:5432/ops   # disposable database
scripts/stack-up.sh
curl -si http://127.0.0.1:8080/readyz | grep X-Instance-Id    # alternates api-1 / api-2
(cd backend && DATABASE_URL=$DATABASE_URL uv run pytest tests/integration/test_postgres_store.py -q)
(cd backend && CHAOS_STACK=1 uv run pytest tests/chaos/test_stack.py -q)   # kills api-2, stops the Collector for 90 s
scripts/stack-down.sh
```

Commands that change the stack:

| Command | What it does |
|---|---|
| `scripts/kill-api.sh 2` | Kills api-2 with SIGKILL and prints `removal_s=<measured>`. Also writes `artifacts/evidence/lb-kill-api2/manifest.json`. Expected about 4 s (2 failed checks × 2 s). |
| `scripts/collector-outage.sh 90` | Stops the Collector for 90 s, then restarts it. |
