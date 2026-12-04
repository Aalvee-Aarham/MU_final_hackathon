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

### Status on the Linux build host (2026-12-04, issue #6; supersedes the Stream 3B "none present" table)

All present and running natively; no Docker daemon, no root. Linux archives, verified against each release's own checksum
file (`sha256sum -c`, all OK) and kept in `tools/dl/`:

| Component | Version | Archive | SHA256 (archive) |
|---|---|---|---|
| otelcol-contrib | 0.111.0 | `otelcol-contrib_0.111.0_linux_amd64.tar.gz` | `bce8ab7431d25529fb8820f0729c8b60b090d0d7e36b9b668aec88698b64439a` |
| Prometheus + promtool | 2.54.1 | `prometheus-2.54.1.linux-amd64.tar.gz` | `31715ef65e8a898d0f97c8c08c03b6b9afe485ac84e1698bcfec90fc6e62924f` |
| Tempo | 2.6.0 | `tempo_2.6.0_linux_amd64.tar.gz` | `6b819914a3f0581b2f8100bdbd008795c9465762748a12348d02f2f7a2ddbebc` |
| Traefik | 3.1.6 | `traefik_v3.1.6_linux_amd64.tar.gz` | `b1f405ab5985121fa54ece00a951781e368bbb8c7e8d3211f66fe4f347a506b7` |
| Loki | 3.2.0 | `loki-linux-amd64.zip` (renamed `loki`) | `cefbb59a6f45a26aa32529af63facd07c85d7bc5bb2eaa0b04a476b5aa0f2305` |
| PostgreSQL | 18.6 (Ubuntu debs) | see below | from the distribution archive (apt verifies signatures) |

PostgreSQL without root: download the distribution packages and unpack them under `tools/bin/pg18` (nothing is installed
system-wide), then add one wrapper per binary that sets `LD_LIBRARY_PATH`:

```bash
mkdir -p tools/dl/pg tools/bin/pg18/root && cd tools/dl/pg
apt-get download postgresql-18 postgresql-client-18 libpq5 postgresql-common postgresql-client-common
for d in *.deb; do dpkg-deb -x "$d" ../../bin/pg18/root; done && cd ../../bin
for n in initdb pg_ctl psql postgres pg_dump createdb; do
  printf '#!/usr/bin/env bash\nR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/pg18/root"\nLD_LIBRARY_PATH="$R/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" exec "$R/usr/lib/postgresql/18/bin/%s" "$@"\n' "$n" > "$n"
  chmod +x "$n"
done
export PATH="$PWD:$PATH"       # from the repo root: export PATH=$PWD/tools/bin:$PATH
```

`scripts/pg-local.sh` puts the server's Unix socket in `runtime/pgsock` on Linux/macOS (the default `/var/run/postgresql`
is not writable by a user cluster); clients always use TCP `127.0.0.1:55432`.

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
