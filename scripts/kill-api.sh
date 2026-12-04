#!/usr/bin/env bash
# R17 drill: kill api-<N> (default 2) hard, then measure how long the LB keeps routing to it.
# Prints removal_s=<seconds> and writes artifacts/evidence/lb-kill-api<N>/manifest.json (measured, not assumed).
source "$(dirname "$0")/_lib.sh"
N="${1:-2}" LB="${LB_URL:-http://127.0.0.1:8080}"
pid=$(pid_get "api-$N"); alive "$pid" || { echo "api-$N is not running" >&2; exit 1; }
kill -9 "$pid"; pid_set "api-$N" ""
python3 - "$LB" "$N" "$ROOT" <<'PY'
import json, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone
lb, n, root = sys.argv[1], sys.argv[2], sys.argv[3]
victim, t0 = f"api-{n}", time.monotonic()
last = t0
while time.monotonic() - t0 < 20:
    try:
        with urllib.request.urlopen(f"{lb}/readyz", timeout=1) as r:
            if r.headers.get("X-Instance-Id") == victim:
                last = time.monotonic()
    except (urllib.error.URLError, OSError):
        last = time.monotonic()  # an error also means the LB still sent traffic to the dead instance
    time.sleep(0.2)
removal = round(last - t0, 2)
out = f"{root}/artifacts/evidence/lb-kill-api{n}"
import os; os.makedirs(out, exist_ok=True)
json.dump({"drill": f"kill-api{n}", "label": "measured", "at_utc": datetime.now(timezone.utc).isoformat(),
           "lb": lb, "removal_s": removal, "expected": "about 4 s (2 failed checks x 2 s)"},
          open(f"{out}/manifest.json", "w"), indent=1)
print(f"removal_s={removal}")
PY
