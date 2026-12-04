#!/usr/bin/env bash
# One command for the demo machine (Linux or Windows Git Bash):
#   PostgreSQL (scripts/pg-local.sh) -> Tempo, Loki, Prometheus, Collector, api-1, api-2, worker, Traefik
#   (scripts/stack-up.sh) -> optional live telemetry for one Part II dataset -> the UI dev server behind the LB.
#   bash scripts/demo-up.sh              # UI on http://localhost:${UI_PORT:-5173}
#   LOAD_DATASET=I bash scripts/demo-up.sh   # also load scenario I into Prometheus/Loki/Tempo for live re-runs
source "$(dirname "$0")/_lib.sh"
cd "$ROOT"
[ -f .env ] || { echo "missing .env: copy .env.example and fill the LLM keys" >&2; exit 1; }
bash scripts/pg-local.sh start
export DATABASE_URL="${DATABASE_URL:-postgresql://ops:ops@127.0.0.1:${PGPORT:-55432}/chabagan}"
bash scripts/stack-up.sh
for _ in $(seq 60); do curl -sf "http://127.0.0.1:$LB_PORT/readyz" >/dev/null && break; sleep 1; done
if [ -n "${LOAD_DATASET:-}" ]; then sleep 10; bash infra/otel/load-dataset.sh "$LOAD_DATASET"; fi
UI_PORT="${UI_PORT:-5173}"
VITE_API_TARGET="http://127.0.0.1:$LB_PORT" start ui npm --prefix frontend run dev -- --port "$UI_PORT" --strictPort
echo "UI http://localhost:$UI_PORT  ·  API via LB http://127.0.0.1:$LB_PORT  ·  stop: bash scripts/demo-down.sh"
