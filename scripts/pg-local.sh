#!/usr/bin/env bash
# User-owned PostgreSQL for the demo (no admin rights, no Windows service): data in runtime/pgdata-demo (gitignored;
# separate from any runtime/pgdata cluster set up by hand per infra/BINARIES.md).
#   bash scripts/pg-local.sh start   # init once, start, create role/databases, migrate
#   bash scripts/pg-local.sh stop
#   bash scripts/pg-local.sh reset   # drop and recreate the demo database (scoped reset: old runs are gone)
# DATABASE_URL=postgresql://ops:ops@127.0.0.1:${PGPORT:-55432}/chabagan   (tests: .../ops_test)
source "$(dirname "$0")/_lib.sh"
PORT="${PGPORT:-55432}" DATA="$RUNTIME/pgdata-demo"
OPTS="-p $PORT -c listen_addresses=127.0.0.1"
# Linux/macOS: the server's Unix socket defaults to /var/run/postgresql, which a user cluster cannot write; keep it in
# runtime/ (clients here always use TCP 127.0.0.1). Windows has no such default, so nothing changes there.
case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) ;; *) mkdir -p "$RUNTIME/pgsock"; OPTS="$OPTS -c unix_socket_directories='$RUNTIME/pgsock'" ;; esac
psql_() { PGCONNECT_TIMEOUT=5 psql -h 127.0.0.1 -p "$PORT" -U postgres -v ON_ERROR_STOP=1 -q "$@" < /dev/null; }
case "${1:-start}" in
  start)
    [ -f "$DATA/PG_VERSION" ] || initdb -D "$DATA" -U postgres --auth=trust -E UTF8 >"$RUNTIME/logs/initdb.log"
    pg_ctl -D "$DATA" status >/dev/null 2>&1 || \
      pg_ctl -D "$DATA" -o "$OPTS" -l "$RUNTIME/logs/postgres.log" start >/dev/null 2>&1 < /dev/null &
    for _ in $(seq 30); do psql_ -c 'select 1' >/dev/null 2>&1 && break; sleep 1; done
    psql_ -tc "select 1 from pg_roles where rolname='ops'" | grep -q 1 || psql_ -c "create role ops login password 'ops' superuser"
    for db in chabagan ops_test; do
      psql_ -tc "select 1 from pg_database where datname='$db'" | grep -q 1 || psql_ -c "create database $db owner ops"
    done
    for db in chabagan ops_test; do  # migrate both: the PostgreSQL integration tests skip on an unmigrated ops_test
      DATABASE_URL="postgresql://ops:ops@127.0.0.1:$PORT/$db" uv run --directory "$ROOT/backend" python -m ops.entrypoints.cli migrate
    done
    echo "PostgreSQL ready: DATABASE_URL=postgresql://ops:ops@127.0.0.1:$PORT/chabagan" ;;
  stop) pg_ctl -D "$DATA" stop -m fast ;;
  reset)
    psql_ -c "drop database if exists chabagan with (force)" -c "create database chabagan owner ops"
    DATABASE_URL="postgresql://ops:ops@127.0.0.1:$PORT/chabagan" uv run --directory "$ROOT/backend" python -m ops.entrypoints.cli migrate ;;
  *) echo "usage: pg-local.sh start|stop|reset" >&2; exit 2 ;;
esac
