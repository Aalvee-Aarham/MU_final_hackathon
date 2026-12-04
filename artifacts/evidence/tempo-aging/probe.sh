#!/usr/bin/env bash
# Tempo aging probe: contract tests + raw TraceQL count every 5 min after a replay. Args: <replay_epoch> <out_log>
cd "$(dirname "$0")/../../../backend"  # run from anywhere
T0=$1 OUT=$2
for i in $(seq 0 9); do
  now=$(date +%s); age=$(( (now - T0) / 60 ))
  res=$(uv run pytest tests/contract -q -p no:cacheprovider 2>&1 | tail -1)
  q=$(curl -s -G http://127.0.0.1:3200/api/search --data-urlencode 'q={ }' --data-urlencode "start=$((now-14400))" --data-urlencode "end=$now" --data-urlencode limit=1000 | python3 -c 'import json,sys; print(len(json.load(sys.stdin).get("traces",[])))' 2>&1)
  qd=$(curl -s -G http://127.0.0.1:3200/api/search --data-urlencode 'q={ }' --data-urlencode limit=1000 | python3 -c 'import json,sys; print(len(json.load(sys.stdin).get("traces",[])))' 2>&1)
  fl=$(curl -s http://127.0.0.1:3200/metrics | grep -E '^tempo_ingester_blocks_flushed_total|^tempo_ingester_traces_created_total' | tr '\n' ' ')
  echo "$(date -u +%H:%M:%S) T+${age}m contract=[$res] traces_4h_window=$q traces_default_window=$qd $fl" | tee -a "$OUT"
  sleep 300
done
