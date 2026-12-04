#!/usr/bin/env bash
# Stop the Collector for <seconds> (default 90), then restart it. Actions and history must be unaffected.
source "$(dirname "$0")/_lib.sh"
SECS="${1:-90}"
need otelcol-contrib
stop collector
sleep "$SECS"
start collector "$BIN/otelcol-contrib" --config=infra/otel/collector.yaml
