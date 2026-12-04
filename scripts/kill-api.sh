#!/usr/bin/env bash
# R17 drill: kill api-<N> (default 2) hard, then measure how long the LB keeps routing to it.
# Prints removal_s=<seconds> and writes artifacts/evidence/lb-kill-api<N>/manifest.json (measured, not assumed).
# A prober (one process, ~20 requests/s) starts BEFORE the kill, so interpreter or process start-up time is never
# inside the measurement; removal = last answer from the victim (or an LB error) after the kill, minus the kill time.
source "$(dirname "$0")/_lib.sh"
N="${1:-2}" LB="${LB_URL:-http://127.0.0.1:$LB_PORT}" WINDOW="${PROBE_SECONDS:-15}"
pid=$(pid_get "api-$N"); alive "$pid" || { echo "api-$N is not running" >&2; exit 1; }
log="$RUNTIME/lb-probe-$N.log" ready="$RUNTIME/lb-probe-$N.ready" killed="$RUNTIME/lb-probe-$N.killed"
rm -f "$log" "$ready" "$killed"
py - "$LB" "$log" "$ready" "$killed" "$WINDOW" <<'PY' &
import os, sys, time, urllib.request
lb, log, ready, killed, window = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], float(sys.argv[5])
open(ready, "w").close()
end = None
with open(log, "w") as f:
    while end is None or time.time() < end:
        if end is None and os.path.exists(killed):
            end = time.time() + window
        t = time.time()
        try:
            with urllib.request.urlopen(f"{lb}/readyz", timeout=1) as r:
                inst = r.headers.get("X-Instance-Id") or "?"
        except Exception:  # an LB error also means traffic still went to the dead instance
            inst = "ERR"
        f.write(f"{t:.3f} {inst}\n")
        f.flush()
        time.sleep(0.05)
PY
prober=$!
until [ -f "$ready" ]; do sleep 0.2; done
sleep 2  # let the prober see both instances before the kill
date +%s.%N > "$killed"
hardkill "$pid"; pid_set "api-$N" ""
wait "$prober"
py - "$log" "$(cat "$killed")" "api-$N" "$ROOT/artifacts/evidence/lb-kill-api$N" "$LB" <<'PY'
import json, os, sys
from datetime import datetime, timezone
log, t0, victim, out, lb = sys.argv[1], float(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5]
rows = [(float(t), i) for t, i in (line.split() for line in open(log) if line.strip())]
before = {i for t, i in rows if t < t0}
after = [(t, i) for t, i in rows if t >= t0]
bad = [t for t, i in after if i in (victim, "ERR")]
removal = round((max(bad) - t0) if bad else 0.0, 2)
os.makedirs(out, exist_ok=True)
json.dump({"drill": f"kill-{victim}", "label": "measured", "at_utc": datetime.now(timezone.utc).isoformat(), "lb": lb,
           "removal_s": removal, "served_before_kill": sorted(before), "probes_after_kill": len(after),
           "probes_to_dead_instance_or_error": len(bad), "served_after_removal": sorted({i for t, i in after if not bad or t > max(bad)}),
           "expected": "at most about 4 s (active health check every 2 s, 1 s timeout)"}, open(f"{out}/manifest.json", "w"), indent=1)
print(f"removal_s={removal}")
PY
