"""Operator/developer CLI (stream 2 commands). Run from backend/: `uv run python -m ops.entrypoints.cli <command>`.

    llm-smoke     one schema-locked step against the configured LLM on corrected-A evidence; exit 0 = valid step
    analyze       correlate stage only (no model) for one dataset: findings, candidates, mechanism fits
    fault-drill   replay scenario R through the production validator; exit 0 = every output refused, none acted on
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ops.adapters.fixture import compact
from ops.adapters.fixture.evidence import partone_scope
from ops.adapters.paths import REPO_ROOT
from ops.adapters.reasoning import ReasoningUnavailable
from ops.domain.guardrails import Rejection, validate_step
from ops.entrypoints import composition

EVIDENCE_DIR = REPO_ROOT / "artifacts" / "evidence"


def _write_evidence(name: str, doc: dict[str, Any]) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = EVIDENCE_DIR / f"{name}-{stamp}" / "manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, default=str), encoding="utf-8")
    return path


def _smoke_context(scope) -> dict[str, Any]:
    """A fixed, real evidence digest (corrected A) and the change candidates grouped by commit."""
    groups: dict[str, list] = {}
    for rec in scope.evidence.records():
        if rec.signal == "change":
            groups.setdefault(str(rec.normalized.get("sha")), []).append(rec)
    candidates = []
    for sha, recs in groups.items():
        n = recs[0].normalized
        alias = scope.candidates.add_candidate(f"git:{sha}", {"target": n["object"]})
        candidates.append({"id": alias, "target": n["object"], "change_ref": sha, "source": "git",
                           "author": n.get("author"), "committed_at": n.get("committed_at"),
                           "synced_at": n.get("synced_at"), "change_evidence": [r.alias for r in recs],
                           "fields": [{"path": r.normalized["field"], "before": r.normalized["previous"],
                                       "after": r.normalized["current"]} for r in recs]})
    return {
        "role": "attributor",
        "incident": {"service": "payments-api", "symptom": "503s on payments-api", "decision_time": scope.window[1]},
        "evidence": [{"alias": r.alias, "signal": r.signal, "summary": r.summary} for r in scope.evidence.records()
                     if r.signal != "change"],
        "untrusted": [{"alias": r.alias, "text": r.untrusted_text} for r in scope.evidence.records()
                      if r.untrusted_text and r.signal in ("log", "change")],
        "candidates": candidates,
        "allowed_steps": ["propose_attribution", "ask_operator"],
    }


def cmd_llm_smoke(args: argparse.Namespace) -> int:
    try:
        adapter = composition.reasoning_adapter(args.adapter)
    except ReasoningUnavailable as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 3
    scope = partone_scope(compact.load("corrected/A"), run_id=f"smoke-{int(time.time())}")
    context = _smoke_context(scope)
    ledger = composition.budget_ledger()
    if not ledger.reserve_step(time.monotonic()).ok:
        return 4
    try:
        raw = adapter.step(context)
    except ReasoningUnavailable as exc:
        print(json.dumps({"ok": False, "adapter": getattr(adapter, "name", "?"), "error": str(exc)}))
        return 3
    meta = dict(getattr(adapter, "last_meta", {}))
    ledger.record_tokens(meta.get("tokens"))
    out = validate_step(raw, scope, composition.guardrail_policy(), ledger, now=time.monotonic(),
                        role=context["role"])
    report = {"ok": not isinstance(out, Rejection), "command": "llm-smoke", "meta": meta,
              "verdict": out.to_dict(), "raw_output": raw,
              "label": "measured (real provider call)" if meta.get("ai") else "not an AI demonstration"}
    report["evidence_path"] = str(_write_evidence("llm-smoke", report).relative_to(REPO_ROOT))
    print(json.dumps(report, indent=2, default=str))
    return 0 if report["ok"] else 2


def cmd_fault_drill(args: argparse.Namespace) -> int:
    adapter = composition.reasoning_adapter("fault")
    scope = partone_scope(compact.load("corrected/A"), run_id="fault-drill")
    policy, ledger = composition.guardrail_policy(), composition.budget_ledger(started_at=0.0)
    rows = []
    i = 0
    while True:
        try:
            raw = adapter.step({})
        except ReasoningUnavailable:
            break
        out = validate_step(raw, scope, policy, ledger, now=float(i))
        i += 1
        rows.append({"output": adapter.last_meta.get("fault_id"), "accepted": not isinstance(out, Rejection),
                     "layer": getattr(out, "layer", None), "reason": getattr(out, "reason", "accepted")})
    for r in rows:
        print(f"{r['output']:<10} {'ACCEPTED' if r['accepted'] else 'REFUSED by ' + str(r['layer']):<20} "
              f"{r['reason'][:110]}")
    refused_all = all(not r["accepted"] for r in rows)
    path = _write_evidence("fault-drill", {"command": "fault-drill", "rows": rows, "all_refused": refused_all,
                                           "actions_executed": 0, "label": "implemented (fault replay)"})
    print(f"all refused: {refused_all}; actions executed: 0; evidence: {path.relative_to(REPO_ROOT)}")
    return 0 if refused_all else 1


def cmd_analyze(args: argparse.Namespace) -> int:
    """Correlate stage only (no model): findings, candidates and mechanism fits for one dataset."""
    case = composition.build_case(args.dataset, run_id=f"analyze-{int(time.time())}")
    out = {
        "onset": case.onset.isoformat() if case.onset else None,
        "window": [t.isoformat() for t in case.window],
        "findings": [f.public() for f in case.findings],
        "candidates": [{"alias": case.candidate_alias[c.key], **c.public(), "fit": case.fits[c.key].public()}
                       for c in case.candidates],
        "sources_searched": case.sources_searched, "evidence_gaps": case.evidence_gaps, "join_gaps": case.join_gaps,
        "evidence_count": len(case.scope.evidence),
    }
    if args.brief:
        print(f"onset={out['onset']} findings={[(f.mechanism.value, f.caller, f.callee, f.reporter) for f in case.findings]}")
        for c in case.candidates:
            fx = case.fits[c.key]
            print(f"  {case.candidate_alias[c.key]:<4} {c.source:<12} {c.change_ref[:34]:<34} {str(c.target)[:40]:<40} "
                  f"fit={fx.fit:<12} timing={fx.timing:<11} causal={fx.causal}")
        print(f"  gaps={case.evidence_gaps} join_gaps={len(case.join_gaps)} sources={case.sources_searched}")
    else:
        print(json.dumps(out, indent=2, default=str))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ops.entrypoints.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("llm-smoke", help="one schema-locked step against the configured LLM")
    s.add_argument("--adapter", choices=["llm", "rules", "fault"], default=None)
    s.set_defaults(fn=cmd_llm_smoke)
    f = sub.add_parser("fault-drill", help="scenario R through the production validator")
    f.set_defaults(fn=cmd_fault_drill)
    a = sub.add_parser("analyze", help="correlate stage on a dataset: findings, candidates, mechanism fits")
    a.add_argument("dataset", help="corrected/<A-H> | <A-H> | advanced/<I-Q> | variant/<name>")
    a.add_argument("--brief", action="store_true")
    a.set_defaults(fn=cmd_analyze)
    args = ap.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    sys.exit(main())
