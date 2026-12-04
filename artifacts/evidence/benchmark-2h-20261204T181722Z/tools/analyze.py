#!/usr/bin/env python3
"""Experiment tooling: per-case analysis table from archived manifests + local labels (local, not official).
Writes analysis.json. Reads only this experiment's archived files and backend/tests/eval/labels.yaml."""

import json
import re
from pathlib import Path

import yaml

EXP = Path(__file__).resolve().parents[1]
REPO = EXP.parents[2]
labels = yaml.safe_load((REPO / "backend/tests/eval/labels.yaml").read_text(encoding="utf-8"))["cases"]
rows = [json.loads(x) for x in (EXP / "index.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
prim = {(r["model"], r["dataset"]): r for r in rows if r["command"] == "attribute" and r["tag"] == "primary"}
order = []
for r in rows:
    if r["command"] == "attribute" and r["tag"] == "primary" and r["dataset"] not in order:
        order.append(r["dataset"])


def man(r):
    return json.loads((REPO / r["manifest_archived"]).read_text(encoding="utf-8"))


out = []
for ds in order:
    lab = labels.get(ds, {})
    row = {"dataset": ds, "label": {k: lab.get(k) for k in ("verdict", "change_ref", "mechanism")}}
    for model in ("rules", "local", "gemini"):
        r = prim.get((model, ds))
        if not r:
            row[model] = "not run"
            continue
        m = man(r)
        p = m.get("proposal") or {}
        cands = p.get("candidates") or []
        alias = {c.get("id"): c.get("change_ref") for c in [*cands, *(p.get("ruled_out") or [])]}
        rej = [e.get("reason", "")[:160] for e in m["events"] if e.get("type") == "guard_rejected"]
        deg = [e.get("reason", "")[:120] for e in m["events"] if e.get("type") == "adapter_degraded"]
        llm_raw = [x for x in m.get("raw_outputs") or [] if x.get("adapter") == "llm" and x.get("text")]
        pre = None
        if llm_raw:
            hit = re.search(r'"ranking"\s*:\s*\[\s*\{\s*"candidate_id"\s*:\s*"(C\d+)"', llm_raw[0]["text"])
            pre = hit.group(1) if hit else None
        reps = None
        if llm_raw:  # crude repetition signal: most frequent JSON string token share in the first raw output
            toks = re.findall(r'"([^"]{1,40})"', llm_raw[0]["text"])
            if toks:
                top = max(set(toks), key=toks.count)
                reps = {"most_common": top, "count": toks.count(top), "of": len(toks)}
        row[model] = {
            "accepted": m.get("accepted"), "fallback_used": m.get("fallback_used"), "proposal_ai": p.get("ai"),
            "declined": p.get("declined"), "top_ref": None if p.get("declined") else (cands[0].get("change_ref")
                                                                                   if cands else None),
            "mechanism": None if p.get("declined") or not cands else cands[0].get("mechanism"),
            "question": p.get("question"), "actions": m.get("actions"),
            "candidate_order_shown": [c.get("id") for c in cands],
            "raw_prefix_first_id": pre, "raw_prefix_first_ref": alias.get(pre) if pre else None,
            "raw_lengths_chars": [x.get("chars") for x in llm_raw], "raw_repetition": reps,
            "guard_rejections": rej, "adapter_degraded": deg, "wall_s": r.get("wall_s"),
            "model_steps_ms": [s.get("duration_ms") for s in (r.get("result") or {}).get("steps", [])
                               if s.get("adapter") == "llm"],
            "model_steps_tokens": [s.get("tokens") for s in (r.get("result") or {}).get("steps", [])
                                   if s.get("adapter") == "llm"],
            "archived": r.get("manifest_archived"), "sha256": r.get("manifest_sha256"),
        }
    out.append(row)
(EXP / "analysis.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
for row in out:
    lo, ge, ru = row["local"], row["gemini"], row["rules"]
    print(row["dataset"], row["label"], "| rules:", ru["declined"] and "DECLINE" or ru["top_ref"],
          "| local prefix:", lo["raw_prefix_first_id"], lo["raw_prefix_first_ref"], "shown", lo["candidate_order_shown"][:3],
          "rep", lo["raw_repetition"], "| gemini:", "AI" if ge["proposal_ai"] else "fallback",
          ge["declined"] and "DECLINE" or ge["top_ref"])
