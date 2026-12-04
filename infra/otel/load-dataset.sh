#!/usr/bin/env bash
# Load one Part II dataset into the live stack (R7): backfill its 72 h counters into Prometheus with the original
# timestamps (offset 0) and replay its OTLP traces/logs through the Collector shifted to "now" (offset recorded in
# runtime/telemetry/loaded.json). Previously loaded fixture series are deleted first, so two datasets never mix.
#
#   bash infra/otel/load-dataset.sh I            # advanced scenario I
#   bash infra/otel/load-dataset.sh http2        # a variant
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DS="${1:?usage: load-dataset.sh <I..Q | variant-name>}"
PROM="${PROMETHEUS_URL:-http://127.0.0.1:9090}"
COMPOSE=(docker compose -f "$ROOT/infra/compose.telemetry.yml")
WORK="$ROOT/runtime/telemetry"
mkdir -p "$WORK"

if [[ "$DS" =~ ^[I-Q]$ ]]; then NAME="advanced/$DS"; else NAME="variant/$DS"; fi

echo "[1/4] delete previously backfilled fixture series (every series without a scrape job label)"
curl -sf -X POST -g "$PROM/api/v1/admin/tsdb/delete_series?match[]={__name__=~\".+\",job=\"\"}" >/dev/null
curl -sf -X POST "$PROM/api/v1/admin/tsdb/clean_tombstones" >/dev/null

echo "[2/4] counters -> OpenMetrics -> promtool blocks (offset 0)"
if python3 -c '' >/dev/null 2>&1; then PY=(python3); else PY=(uv run --no-project python); fi
"${PY[@]}" "$ROOT/reference/official/tools/counters_to_openmetrics.py" "$DS" | tr -d '\r' > "$WORK/counters.om"  # Windows CRLF
if command -v docker >/dev/null 2>&1 && "${COMPOSE[@]}" ps prometheus >/dev/null 2>&1; then
  "${COMPOSE[@]}" cp "$WORK/counters.om" prometheus:/tmp/counters.om
  "${COMPOSE[@]}" exec -T prometheus sh -c 'rm -rf /tmp/blocks && promtool tsdb create-blocks-from openmetrics /tmp/counters.om /tmp/blocks >/dev/null && cp -r /tmp/blocks/* /prometheus/ && rm -rf /tmp/blocks /tmp/counters.om'
  "${COMPOSE[@]}" restart prometheus >/dev/null
else  # native Path B: promtool from tools/bin into the stack-up storage dir, then restart Prometheus
  source "$ROOT/scripts/_lib.sh"
  rm -rf "$WORK/blocks"
  "$BIN/promtool" tsdb create-blocks-from openmetrics "$WORK/counters.om" "$WORK/blocks" >/dev/null
  stop prometheus
  cp -r "$WORK/blocks/"* "$RUNTIME/prom/"
  start_prometheus
fi
for _ in $(seq 1 30); do curl -sf "$PROM/-/ready" >/dev/null && break; sleep 1; done

echo "[3/4] replay OTLP traces and logs through the Collector (shift to now, offset recorded)"
cd "$ROOT/backend"
uv run python -m ops.entrypoints.cli replay "$NAME"

echo "[4/4] wait for the tail sampler (decision_wait 10 s) and ingestion"
sleep 15
echo "loaded $NAME"
