#!/usr/bin/env bash
# Experiment tooling: the fixed 12-case schedule (plan section 3). Odd cases: local first; even cases: Gemini first.
# Rules reference once per case. Settings per ledger rulings R1-R3. Stops starting cases at the cutoff (minute 90).
cd "$(dirname "$0")/../../../.." || exit 1
EV=artifacts/evidence/benchmark-2h-20261204T181722Z
CUTOFF_EPOCH=$(date -u -d "2026-12-04T19:47:22Z" +%s)
export BENCH_TIMEOUT_S=120 BENCH_OUTER_S=300 BENCH_RESPONSE_FORMAT=json_schema
CASES=(corrected/A corrected/B corrected/C corrected/D corrected/F corrected/G advanced/I advanced/K advanced/L advanced/P advanced/Q variant/http2)
run() { # model dataset order
  if [ "$1" = gemini ]; then BENCH_REASONING_EFFORT=none python3 $EV/tools/run_case.py gemini attribute "$2" --order "$3";
  else BENCH_REASONING_EFFORT= python3 $EV/tools/run_case.py "$1" attribute "$2" --order "$3"; fi
}
i=0
for ds in "${CASES[@]}"; do
  i=$((i+1))
  if [ "$(date -u +%s)" -ge "$CUTOFF_EPOCH" ]; then echo "CUTOFF before case $i $ds" | tee -a $EV/schedule.log; continue; fi
  echo "$(date -u +%T) case $i $ds" | tee -a $EV/schedule.log
  if [ $((i % 2)) -eq 1 ]; then run local "$ds" $i; run gemini "$ds" $i; else run gemini "$ds" $i; run local "$ds" $i; fi
  run rules "$ds" $i
done 2>&1 | tee -a $EV/schedule.log
echo "$(date -u +%T) SCHEDULE DONE" | tee -a $EV/schedule.log
