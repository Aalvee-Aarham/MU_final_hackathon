#!/usr/bin/env bash
# Experiment helper: run `attribute <case> --adapter <adapter> --loop` for each case; print one summary line per case.
# usage: smoke_hybrid.sh <adapter> <case> [<case> ...]
cd /home/frostflux/Ahnaf_Shafin/Hackathon/MU_Final/MU_final_hackathon/backend || exit 1
adapter=$1; shift
for ds in "$@"; do
  s=$(date +%s)
  out=$(timeout 400 uv run python -m ops.entrypoints.cli attribute "$ds" --adapter "$adapter" --loop --brief 2>&1)
  m=$(echo "$out" | grep -o "artifacts/evidence/[^ ]*manifest.json")
  if [ -z "$m" ]; then echo "$ds NO MANIFEST: $(echo "$out" | tail -2)"; continue; fi
  python3 - "$ds" "../$m" "$(( $(date +%s)-s ))" <<'EOF'
import json, sys
ds, path, secs = sys.argv[1], sys.argv[2], sys.argv[3]
d = json.load(open(path)); p = d["proposal"]; dl = d.get("deliberation") or {}; dec = dl.get("decision") or {}
top = None if p["declined"] else p["candidates"][0]["change_ref"]
votes = [(v or {}).get("decision", "INVALID") + "/" + str((v or {}).get("candidate_id")) for v in dec.get("votes", [])]
preds = [(x["candidate_id"], x["kind"][:4], x["value"][:12], x["verdict"][:4]) for x in dl.get("predictions", [])]
print(ds, "top=", top, "ai=", p["ai"], "fb=", d.get("fallback_used"), "dec=", dec.get("decision"), votes,
      "| reason:", (dec.get("reason") or "")[:90], "| preds:", preds[:9], "| reads:", [r["tool"] for r in dl.get("reads", [])],
      "| expl:", (dl.get("explanation") or {}).get("source", "")[:5], f"{secs}s", flush=True)
EOF
done
