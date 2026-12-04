#!/usr/bin/env bash
# Fire one Alertmanager-format webhook at the API (roadmap #1 demo). It starts the run that config/alerts.yaml routes
# the alert to; sending the same alert again is answered "duplicate" and starts nothing.
#   ALERT_WEBHOOK_TOKEN=... bash scripts/demo-alert.sh [alertname] [fingerprint]
set -euo pipefail
URL="${URL:-http://127.0.0.1:${LB_PORT:-8080}}/integrations/alertmanager"
TOKEN="${ALERT_WEBHOOK_TOKEN:?set ALERT_WEBHOOK_TOKEN (same value as the APIs)}"
NAME="${1:-PaymentsApiErrorBudgetBurn}"
FP="${2:-demo-$(date +%s)}"
STARTS="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
curl -sS -X POST "$URL" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" --data-binary @- <<JSON
{"version":"4","status":"firing","receiver":"cha-bagan","groupKey":"{}:{alertname=\"$NAME\"}",
 "commonLabels":{},"commonAnnotations":{},"externalURL":"http://alertmanager.local",
 "alerts":[{"status":"firing","fingerprint":"$FP","startsAt":"$STARTS","endsAt":"0001-01-01T00:00:00Z",
   "labels":{"alertname":"$NAME","service":"payments-api","severity":"page"},
   "annotations":{"summary":"payments-api is burning its error budget"}}]}
JSON
echo
