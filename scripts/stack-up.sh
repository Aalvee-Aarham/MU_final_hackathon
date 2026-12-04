#!/usr/bin/env bash
# Start the native local stack (Path B, plan.md §14.5; Linux or Windows Git Bash). Missing binaries are reported
# BLOCKED and skipped. Ports: API1_PORT/API2_PORT (default 8001/8002), LB_PORT (default 8080).
source "$(dirname "$0")/_lib.sh"
: "${DATABASE_URL:?set DATABASE_URL to the shared PostgreSQL (APIs and worker share it; no process-local truth)}"
export DATABASE_URL OTEL_EXPORTER_OTLP_ENDPOINT="${OTEL_EXPORTER_OTLP_ENDPOINT:-http://127.0.0.1:4318}"
mkdir -p "$RUNTIME/tempo" "$RUNTIME/loki"
need tempo && start tempo "$BIN/tempo" -config.file=infra/tempo/tempo.yaml || true
need loki && start loki "$BIN/loki" -config.file=infra/loki/loki.yaml || true
need prometheus && start_prometheus || true
need otelcol-contrib && start collector "$BIN/otelcol-contrib" --config=infra/otel/collector.yaml || true
port_check api-1 "$API1_PORT" && port_check api-2 "$API2_PORT" && port_check traefik "$LB_PORT" || exit 1
uv run --directory backend python -m ops.entrypoints.cli migrate >>"$RUNTIME/logs/migrate.log" 2>&1 \
  || { echo "migration failed; see runtime/logs/migrate.log" >&2; exit 1; }
INSTANCE_ID=api-1 start api-1 uv run --directory backend uvicorn ops.entrypoints.api:app --host 127.0.0.1 --port "$API1_PORT"
INSTANCE_ID=api-2 start api-2 uv run --directory backend uvicorn ops.entrypoints.api:app --host 127.0.0.1 --port "$API2_PORT"
INSTANCE_ID=worker-1 start worker uv run --directory backend python -m ops.entrypoints.worker
need traefik && start traefik "$BIN/traefik" --configFile="$(lb_config)" || true
echo "LB http://127.0.0.1:$LB_PORT  (smoke: curl -si http://127.0.0.1:$LB_PORT/readyz | grep X-Instance-Id)"
