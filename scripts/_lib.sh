# Shared helpers for the native stack (Path B; Linux and Windows Git Bash). Sourced, not executed.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME="${CHABAGAN_RUNTIME:-$ROOT/runtime}"
BIN="$ROOT/tools/bin"
PIDS="$RUNTIME/pids.json"
API1_PORT="${API1_PORT:-8001}" API2_PORT="${API2_PORT:-8002}" LB_PORT="${LB_PORT:-8080}"
mkdir -p "$RUNTIME/logs"
[ -f "$PIDS" ] || echo '{}' > "$PIDS"

# py: a real Python (on Windows `python3` is often the Microsoft Store stub, so fall back to uv's interpreter).
py() { if python3 -c '' >/dev/null 2>&1; then python3 "$@"; else uv run --no-project python "$@"; fi; }

# pid_set <name> [pid]: record a PID, or forget it when no PID is given.
pid_set() { py -c 'import json,sys; p,k,v=sys.argv[1:]; d=json.load(open(p)); d.pop(k,None); d.update({k:int(v)} if v else {}); json.dump(d,open(p,"w"),indent=1)' "$PIDS" "$1" "${2:-}"; }
pid_get() { py -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2],""))' "$PIDS" "$1"; }
alive() { [ -n "${1:-}" ] && kill -0 "$1" 2>/dev/null; }
any_alive() { local p; for p in "$@"; do alive "$p" && return 0; done; return 1; }

# tree <pid>: the pid and all its descendants, children first. A recorded PID can be a wrapper (`uv run` -> python
# uvicorn): signalling only the wrapper orphans the real server, which keeps listening (2026-12-04 Linux kill-api drill).
tree() { local c; for c in $(pgrep -P "$1" 2>/dev/null); do tree "$c"; done; echo "$1"; }

# hardkill <pid>: kill the process tree. On Windows a bash PID wraps a native process tree (uv -> python), so the
# native tree is killed with taskkill; elsewhere SIGKILL to every process of the tree.
hardkill() {
  if [ -r "/proc/$1/winpid" ] && command -v taskkill >/dev/null; then taskkill //F //T //PID "$(cat "/proc/$1/winpid")" >/dev/null 2>&1 || true
  else kill -9 $(tree "$1") 2>/dev/null || true; fi
}

# start <name> <cmd...>: background the process from the repo root, log to runtime/logs/<name>.log.
start() {
  local name=$1; shift
  if alive "$(pid_get "$name")"; then echo "$name already running (pid $(pid_get "$name"))"; return; fi
  (cd "$ROOT" && exec "$@") >>"$RUNTIME/logs/$name.log" 2>&1 &
  pid_set "$name" $!
  echo "started $name pid $! (log runtime/logs/$name.log)"
}

# port_check <name> <port>: refuse to start <name> when <port> is already held by a process this stack did not start.
# Otherwise the new server fails to bind, "started" is still printed and the LB silently routes to the stranger.
port_check() {
  local name=$1 port=$2
  alive "$(pid_get "$name")" && return 0
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
    echo "ERROR: port $port (for $name) is already in use by another process; stop it or set a different port" >&2
    return 1
  fi
}

stop() {
  local name=$1 pid; pid=$(pid_get "$name")
  if alive "$pid"; then
    if [ -r "/proc/$pid/winpid" ]; then hardkill "$pid"; echo "stopped $name"; pid_set "$name" ""; return; fi
    local procs; procs=$(tree "$pid")  # captured before the wrapper exits and its children are re-parented
    kill $procs 2>/dev/null || true
    for _ in $(seq 20); do any_alive $procs || break; sleep 0.25; done
    any_alive $procs && kill -9 $procs 2>/dev/null; echo "stopped $name"
  fi
  pid_set "$name" ""
}

# need <binary>: true if tools/bin/<binary> exists; otherwise print an explicit BLOCKED line (never pretend).
need() { [ -x "$BIN/$1" ] || [ -x "$BIN/$1.exe" ] && return 0; echo "BLOCKED: $BIN/$1 missing; see infra/BINARIES.md" >&2; return 1; }

start_prometheus() {
  mkdir -p "$RUNTIME/prom"
  start prometheus "$BIN/prometheus" --config.file=infra/prometheus/prometheus.yml \
    --storage.tsdb.path="$RUNTIME/prom" --storage.tsdb.retention.time=30d --web.enable-remote-write-receiver \
    --web.enable-admin-api --enable-feature=exemplar-storage --web.listen-address=127.0.0.1:9090
}

# lb_config: the Traefik config for the configured API ports (runtime copy; the checked-in files stay the default).
lb_config() {
  mkdir -p "$RUNTIME/lb"
  local native; native=$(cygpath -m "$RUNTIME" 2>/dev/null || echo "$RUNTIME")  # native exe reads this path
  sed -e "s#127.0.0.1:8001#127.0.0.1:$API1_PORT#; s#127.0.0.1:8002#127.0.0.1:$API2_PORT#" "$ROOT/infra/lb/dynamic.yml" > "$RUNTIME/lb/dynamic.yml"
  sed -e "s#127.0.0.1:8080#127.0.0.1:$LB_PORT#; s#filename: infra/lb/dynamic.yml#filename: $native/lb/dynamic.yml#" "$ROOT/infra/lb/traefik.yml" > "$RUNTIME/lb/traefik.yml"
  echo "$RUNTIME/lb/traefik.yml"
}
