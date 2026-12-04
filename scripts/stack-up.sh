#!/usr/bin/env bash
# Start the native local stack (Path B, plan.md §14.5). Missing binaries are reported BLOCKED and skipped.
source "$(dirname "$0")/_lib.sh"
: "${DATABASE_URL:?set DATABASE_URL to the shared PostgreSQL (APIs and worker share it; no process-local truth)}"
export DATABASE_URL OTEL_EXPORTER_OTLP_ENDPOINT="${OTEL_EXPORTER_OTLP_ENDPOINT:-http://127.0.0.1:4318}"
mkdir -p "$RUNTIME/prom"
need tempo && start tempo "$BIN/tempo" -config.file=infra/tempo/tempo.yaml || true
need loki && start loki "$BIN/loki" -config.file=infra/loki/loki.yaml || true
need prometheus && start prometheus "$BIN/prometheus" --config.file=infra/prometheus/prometheus.yml \
  --storage.tsdb.path="$RUNTIME/prom" --storage.tsdb.retention.time=30d --web.enable-remote-write-receiver \
  --enable-feature=exemplar-storage --web.listen-address=127.0.0.1:9090 || true
need otelcol-contrib && start collector "$BIN/otelcol-contrib" --config=infra/otel/collector.yaml || true
uv run --directory backend python -m ops.entrypoints.cli migrate >>"$RUNTIME/logs/migrate.log" 2>&1 \
  || { echo "migration failed; see runtime/logs/migrate.log" >&2; exit 1; }
for n in 1 2; do
  INSTANCE_ID="api-$n" start "api-$n" uv run --directory backend uvicorn ops.entrypoints.api:app \
    --host 127.0.0.1 --port "800$n"
done
INSTANCE_ID=worker-1 start worker uv run --directory backend python -m ops.entrypoints.worker
need traefik && start traefik "$BIN/traefik" --configFile=infra/lb/traefik.yml || true
echo "LB http://127.0.0.1:8080  (smoke: curl -si http://127.0.0.1:8080/readyz | grep X-Instance-Id)"
