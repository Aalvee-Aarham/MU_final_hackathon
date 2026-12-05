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
if command -v docker >/dev/null 2>&1 && [ -n "$("${COMPOSE[@]}" ps -q --status running prometheus 2>/dev/null)" ]; then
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

# Tempo's ingester joins its ring some time after start; spans replayed before that are not searchable reliably.
for url in "${TEMPO_URL:-http://127.0.0.1:3200}/ready" "${LOKI_URL:-http://127.0.0.1:3100}/ready"; do
  for _ in $(seq 1 120); do [ "$(curl -s "$url")" = "ready" ] && break; sleep 1; done
  [ "$(curl -s "$url")" = "ready" ] || { echo "not ready after 120 s: $url" >&2; exit 1; }
done
echo "[3/4] replay OTLP traces and logs through the Collector (shift to now, offset recorded)"
cd "$ROOT/backend"
uv run python -m ops.entrypoints.cli replay "$NAME"

# A span is searchable only after the tail sampler decides (decision_wait 10 s) and Tempo cuts the idle trace into its
# head block (trace_idle_period + flush_check_period, 10 s each); a fixed 15 s sleep lost that race (2026-12-04: the
# contract test failed 2/6 right after a load, 6/6 five minutes later). Wait until this replay's error traces are
# searchable and their count holds across two polls.
echo "[4/4] wait until Tempo serves this replay's error traces"
RID="$("${PY[@]}" -c 'import json,sys; print(json.load(open(sys.argv[1]))["replay_id"])' "$ROOT/runtime/telemetry/loaded.json")"
count_errors() {
  curl -sG "${TEMPO_URL:-http://127.0.0.1:3200}/api/search" --data-urlencode "limit=500" \
    --data-urlencode "q={resource.cha_bagan.replay_id=\"$RID\" && status=error}" \
    --data-urlencode "start=$(( $(date +%s) - 7200 ))" --data-urlencode "end=$(( $(date +%s) + 60 ))" |
    "${PY[@]}" -c 'import json,sys; print(len(json.load(sys.stdin).get("traces") or []))' 2>/dev/null || echo 0
}
prev=-1 n=0
for _ in $(seq 1 12); do
  sleep 10; n="$(count_errors)"
  [ "$n" -gt 0 ] && [ "$n" = "$prev" ] && break
  prev="$n"
done
[ "$n" -gt 0 ] && [ "$n" = "$prev" ] || { echo "Tempo did not settle on replay $RID error traces in 120 s (last count $n)" >&2; exit 1; }
echo "loaded $NAME (replay $RID, $n error traces searchable)"
