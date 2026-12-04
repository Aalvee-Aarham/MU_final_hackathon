# Native stack binaries (Path B on Linux)

`plan.md` §14.5 describes Path B for Windows (`.ps1`). This branch was built on a Linux host, so it ships `scripts/*.sh` twins with the same names and behaviour:

- PIDs are written to `runtime/pids.json`.
- Logs go to `runtime/logs/<name>.log`.
- A missing binary prints a `BLOCKED:` line and is skipped. It is never reported as running.

The binaries live in `tools/bin/`, which git ignores. Download each one from its official release page and check the published checksum.

| `tools/bin/` name | Project | Source | Used for |
|---|---|---|---|
| `otelcol-contrib` | OpenTelemetry Collector Contrib | github.com/open-telemetry/opentelemetry-collector-releases/releases | R7/R13 telemetry in, plant scrape |
| `prometheus` | Prometheus 2.54.x | github.com/prometheus/prometheus/releases | metrics, SLI queries |
| `tempo` | Grafana Tempo | github.com/grafana/tempo/releases | traces |
| `loki` | Grafana Loki | github.com/grafana/loki/releases (rename `loki-linux-amd64`) | logs |
| `traefik` | Traefik v3 | github.com/traefik/traefik/releases | R17 active health-checked LB |
| — (system) | PostgreSQL 17 | distribution package | shared store (`DATABASE_URL`) |
| — (system) | git ≥ 2.40 | distribution package | R11 PR saga (local bare repo) |

## Status on the build host (2026-12-04)

| Component | Present | Consequence |
|---|---|---|
| git 2.53 | yes | the PR saga runs against a real repository in tests |
| PostgreSQL | no | `tests/integration/test_postgres_store.py` is skipped (BLOCKED) |
| Docker daemon | no | Path A (`infra/compose.override.yml`, HAProxy) was not written, because it can't be tested here |
| Traefik, otelcol-contrib, Prometheus, Tempo, Loki | no | `tests/chaos/test_stack.py` is skipped (BLOCKED); `/platform/status` reports the telemetry exporter as degraded |

## Recovery (run once the binaries and PostgreSQL exist)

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
