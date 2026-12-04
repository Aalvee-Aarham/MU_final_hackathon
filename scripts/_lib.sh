# Shared helpers for the native Linux stack (Path B). Sourced, not executed.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME="${CHABAGAN_RUNTIME:-$ROOT/runtime}"
BIN="$ROOT/tools/bin"
PIDS="$RUNTIME/pids.json"
mkdir -p "$RUNTIME/logs"
[ -f "$PIDS" ] || echo '{}' > "$PIDS"

# pid_set <name> [pid]: record a PID, or forget it when no PID is given.
pid_set() { python3 -c 'import json,sys; p,k,v=sys.argv[1:]; d=json.load(open(p)); d.pop(k,None); d.update({k:int(v)} if v else {}); json.dump(d,open(p,"w"),indent=1)' "$PIDS" "$1" "${2:-}"; }
pid_get() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2],""))' "$PIDS" "$1"; }
alive() { [ -n "${1:-}" ] && kill -0 "$1" 2>/dev/null; }

# start <name> <cmd...>: background the process from the repo root, log to runtime/logs/<name>.log.
start() {
  local name=$1; shift
  if alive "$(pid_get "$name")"; then echo "$name already running (pid $(pid_get "$name"))"; return; fi
  (cd "$ROOT" && exec "$@") >>"$RUNTIME/logs/$name.log" 2>&1 &
  pid_set "$name" $!
  echo "started $name pid $! (log runtime/logs/$name.log)"
}

stop() {
  local name=$1 pid; pid=$(pid_get "$name")
  if alive "$pid"; then kill "$pid"; for _ in $(seq 20); do alive "$pid" || break; sleep 0.25; done; alive "$pid" && kill -9 "$pid"; echo "stopped $name"; fi
  pid_set "$name" ""
}

# need <binary>: true if tools/bin/<binary> exists; otherwise print an explicit BLOCKED line (never pretend).
need() { [ -x "$BIN/$1" ] && return 0; echo "BLOCKED: $BIN/$1 missing; see infra/BINARIES.md" >&2; return 1; }
