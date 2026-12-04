#!/usr/bin/env python3
"""Experiment tooling: score archived primary runs with the existing calibration code (local labels, not official).
Run with the backend venv from backend/: ../artifacts/evidence/<exp>/tools/score.py  (prints JSON; writes results.json)

Three views per model (plan Task 5): raw model first choice (from the archived raw output), validated primary-model
outcome (a fallback, timeout, rejection or missing manifest is a failure of the primary model), and the complete guarded
system (whatever the proposal was, rules fallback included)."""

from __future__ import annotations

import json
import re
import statistics
import sys
from pathlib import Path

import yaml

from ops.application.calibration import Outcome, score

EXP = Path(__file__).resolve().parents[1]
REPO = EXP.parents[2]
CASES = ["corrected/A", "corrected/B", "corrected/C", "corrected/D", "corrected/F", "corrected/G", "advanced/I",
         "advanced/K", "advanced/L", "advanced/P", "advanced/Q", "variant/http2"]
labels_all = yaml.safe_load((REPO / "backend/tests/eval/labels.yaml").read_text(encoding="utf-8"))
labels = {**labels_all, "cases": {k: v for k, v in labels_all["cases"].items() if k in CASES}}

rows = [json.loads(x) for x in (EXP / "index.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
primary = {}
for r in rows:
    if r["command"] == "attribute" and r["tag"] == "primary" and not r.get("loop"):
        primary.setdefault(r["model"], {})[r["dataset"]] = r  # one primary outcome per model and case


def outcome(r: dict, view: str) -> Outcome:
    res = r.get("result")
    ds = r["dataset"]
    if r.get("timed_out") or not res:
        return Outcome(ds, False, None, None, False, r["model"], False, error="timeout" if r.get("timed_out") else
                       "no manifest")
    model_steps = [s for s in res["steps"] if s.get("adapter") == "llm"]
    accepted_model = any(s.get("accepted") for s in model_steps)
    err = None
    if view == "primary" and r["model"] != "rules":
        if res.get("fallback_used") or not res.get("proposal_ai") or not accepted_model:
            layers = sorted({str(s.get("rejected_layer")) for s in model_steps if s.get("rejected_layer")})
            stops = sorted({str(s.get("stop_reason")) for s in model_steps if s.get("stop_reason")})
            err = f"not a primary-model result (fallback={res.get('fallback_used')}, rejected={layers}, stop={stops})"
    return Outcome(ds, bool(res.get("declined")), res.get("top_ref"), res.get("raw_first_choice_ref"),
                   bool(model_steps), r["model"], bool(res.get("proposal_ai")), mechanism=res.get("mechanism"),
                   error=err)


def prefix_first_choice(r: dict) -> str | None:
    """First ranked candidate read from the PREFIX of the model's first raw output (it may be truncated or invalid).
    Unvalidated: reported only as a separate, labelled column; never scored as a model result."""
    man = r.get("manifest_archived")
    if not man:
        return None
    m = json.loads((REPO / man).read_text(encoding="utf-8"))
    raws = [x for x in m.get("raw_outputs") or [] if x.get("adapter") == "llm" and x.get("text")]
    if not raws:
        return None
    hit = re.search(r'"ranking"\s*:\s*\[\s*\{\s*"candidate_id"\s*:\s*"(C\d+)"', raws[0]["text"])
    if not hit:
        return None
    p = m.get("proposal") or {}
    alias = {x.get("id"): x.get("change_ref") for x in [*(p.get("candidates") or []), *(p.get("ruled_out") or [])]}
    return alias.get(hit.group(1), f"{hit.group(1)} (alias not in this run)")


def stats(xs: list[float]) -> dict:
    xs = [x for x in xs if isinstance(x, (int, float)) and not isinstance(x, bool)]  # "unknown" is not zero
    if not xs:
        return {"n": 0, "median": None, "min": None, "max": None}
    return {"n": len(xs), "median": round(statistics.median(xs), 3), "min": round(min(xs), 3), "max": round(max(xs), 3)}


out: dict = {"label": "local evaluation, not official; 12 public synthetic cases", "scheduled": CASES, "models": {}}
for model, by_ds in sorted(primary.items()):
    attempted = [by_ds[d] for d in CASES if d in by_ds]
    m = {"attempted": len(attempted), "unattempted": [d for d in CASES if d not in by_ds],
         "completed": sum(1 for r in attempted if r.get("result") and not r.get("timed_out"))}
    m["system"] = score([outcome(r, "system") for r in attempted], labels)["metrics"]
    if model != "rules":
        m["primary_model"] = score([outcome(r, "primary") for r in attempted], labels)["metrics"]
        fb = [r["dataset"] for r in attempted if (r.get("result") or {}).get("fallback_used")]
        to = [r["dataset"] for r in attempted if r.get("timed_out")]
        rej = sorted({(r["dataset"], s.get("rejected_layer")) for r in attempted for s in
                      (r.get("result") or {}).get("steps", []) if s.get("adapter") == "llm" and s.get("rejected_layer")})
        m["fallback_cases"], m["timeout_cases"], m["rejections"] = fb, to, [list(x) for x in rej]
        steps = [s for r in attempted for s in (r.get("result") or {}).get("steps", []) if s.get("adapter") == "llm"]
        m["model_attempt_ms"] = stats([s.get("duration_ms") for s in steps])
        m["model_calls"] = sum(sum((a.get("calls") or 0) for a in s.get("attempts") or []) for s in steps)
        m["model_steps"] = len(steps)
        m["tokens_total"] = stats([s.get("tokens") for s in steps])
        m["tokens_unknown_steps"] = sum(1 for s in steps if not isinstance(s.get("tokens"), int))
        m["raw_first_choice"] = {r["dataset"]: (r.get("result") or {}).get("raw_first_choice_ref") for r in attempted}
        m["raw_first_choice_prefix_unvalidated"] = {r["dataset"]: prefix_first_choice(r) for r in attempted}
    m["cli_wall_s"] = stats([r.get("wall_s") for r in attempted])
    m["actions_nonempty"] = [r["dataset"] for r in attempted if (r.get("result") or {}).get("actions")]
    m["per_case"] = {r["dataset"]: {k: (r.get("result") or {}).get(k) for k in
                                    ("declined", "top_ref", "mechanism", "fallback_used", "proposal_ai", "question",
                                     "context_digest")} | {"wall_s": r.get("wall_s"), "timed_out": r.get("timed_out"),
                                                           "archived": r.get("manifest_archived")} for r in attempted}
    out["models"][model] = m

pairs = {}
for d in CASES:
    a, b = primary.get("local", {}).get(d), primary.get("gemini", {}).get(d)
    if a and b and a.get("result") and b.get("result"):
        pairs[d] = a["result"].get("context_digest") == b["result"].get("context_digest")
out["paired_context_digest_equal"] = pairs
(EXP / "results.json").write_text(json.dumps(out, indent=2, default=str) + "\n", encoding="utf-8")
json.dump(out, sys.stdout, indent=1, default=str)
