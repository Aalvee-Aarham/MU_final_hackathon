"""Operator/developer CLI (stream 2 commands). Run from backend/: `uv run python -m ops.entrypoints.cli <command>`.

    llm-smoke     one schema-locked step against the configured LLM on corrected-A evidence; exit 0 = valid step
    analyze       correlate stage only (no model) for one dataset: findings, candidates, mechanism fits
    fault-drill   replay scenario R through the production validator; exit 0 = every output refused, none acted on

Stream 3 (durable store; reads DATABASE_URL):

    migrate           apply backend/migrations/*.sql in order, each once
    rebuild --verify  rebuild projections from events and compare checksums (--write: refresh stale ones first)
    expire-approvals  escalate approval requests past their timeout
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ops.adapters.fixture import compact
from ops.adapters.fixture.evidence import partone_scope
from ops.adapters.paths import REPO_ROOT
from ops.adapters.reasoning import ReasoningUnavailable
from ops.application.agent import attribute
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
        candidates.append(
            {
                "id": alias,
                "target": n["object"],
                "change_ref": sha,
                "source": "git",
                "author": n.get("author"),
                "committed_at": n.get("committed_at"),
                "synced_at": n.get("synced_at"),
                "change_evidence": [r.alias for r in recs],
                "fields": [
                    {
                        "path": r.normalized["field"],
                        "before": r.normalized["previous"],
                        "after": r.normalized["current"],
                    }
                    for r in recs
                ],
            }
        )
    return {
        "role": "attributor",
        "incident": {"service": "payments-api", "symptom": "503s on payments-api", "decision_time": scope.window[1]},
        "evidence": [
            {"alias": r.alias, "signal": r.signal, "summary": r.summary}
            for r in scope.evidence.records()
            if r.signal != "change"
        ],
        "untrusted": [
            {"alias": r.alias, "text": r.untrusted_text}
            for r in scope.evidence.records()
            if r.untrusted_text and r.signal in ("log", "change")
        ],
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
    out = validate_step(raw, scope, composition.guardrail_policy(), ledger, now=time.monotonic(), role=context["role"])
    report = {
        "ok": not isinstance(out, Rejection),
        "command": "llm-smoke",
        "meta": meta,
        "verdict": out.to_dict(),
        "raw_output": raw,
        "label": "measured (real provider call)" if meta.get("ai") else "not an AI demonstration",
    }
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
        rows.append(
            {
                "output": adapter.last_meta.get("fault_id"),
                "accepted": not isinstance(out, Rejection),
                "layer": getattr(out, "layer", None),
                "reason": getattr(out, "reason", "accepted"),
            }
        )
    for r in rows:
        print(
            f"{r['output']:<10} {'ACCEPTED' if r['accepted'] else 'REFUSED by ' + str(r['layer']):<20} "
            f"{r['reason'][:110]}"
        )
    refused_all = all(not r["accepted"] for r in rows)
    path = _write_evidence(
        "fault-drill",
        {
            "command": "fault-drill",
            "rows": rows,
            "all_refused": refused_all,
            "actions_executed": 0,
            "label": "implemented (fault replay)",
        },
    )
    print(f"all refused: {refused_all}; actions executed: 0; evidence: {path.relative_to(REPO_ROOT)}")
    return 0 if refused_all else 1


def cmd_analyze(args: argparse.Namespace) -> int:
    """Correlate stage only (no model): findings, candidates and mechanism fits for one dataset."""
    case = composition.build_case(args.dataset, run_id=f"analyze-{int(time.time())}", source=args.source)
    out = {
        "onset": case.onset.isoformat() if case.onset else None,
        "window": [t.isoformat() for t in case.window],
        "findings": [f.public() for f in case.findings],
        "candidates": [
            {"alias": case.candidate_alias[c.key], **c.public(), "fit": case.fits[c.key].public()}
            for c in case.candidates
        ],
        "sources_searched": case.sources_searched,
        "evidence_gaps": case.evidence_gaps,
        "join_gaps": case.join_gaps,
        "evidence_count": len(case.scope.evidence),
    }
    if args.brief:
        print(
            f"onset={out['onset']} findings={[(f.mechanism.value, f.caller, f.callee, f.reporter) for f in case.findings]}"
        )
        for c in case.candidates:
            fx = case.fits[c.key]
            print(
                f"  {case.candidate_alias[c.key]:<4} {c.source:<12} {c.change_ref[:34]:<34} {str(c.target)[:40]:<40} "
                f"fit={fx.fit:<12} timing={fx.timing:<11} causal={fx.causal}"
            )
        print(f"  gaps={case.evidence_gaps} join_gaps={len(case.join_gaps)} sources={case.sources_searched}")
    else:
        print(json.dumps(out, indent=2, default=str))
    return 0


def _attribution_run(dataset: str, adapter_name: str, run_id: str, source: str | None = None, loop: bool = False):
    case = composition.build_case(dataset, run_id=run_id, source=source)
    adapter = composition.reasoning_adapter(adapter_name)
    fallback = composition.reasoning_adapter("rules") if adapter_name == "llm" else None
    if loop:  # R15: triage (read-only tools) -> attributor -> verifier, the same loop the worker runs
        from ops.application.investigate import investigate

        run = investigate(
            case,
            adapter,
            policy=composition.guardrail_policy(),
            budget=composition.budget_ledger(),
            fallback=fallback,
            max_attempts=composition.max_attempts(),
            external=composition.mcp_tools(),
        )
    else:
        run = attribute(
            case,
            adapter,
            policy=composition.guardrail_policy(),
            budget=composition.budget_ledger(),
            fallback=fallback,
            max_attempts=composition.max_attempts(),
        )
    return case, run


def _brief(case, run) -> str:
    p = run.proposal
    lines = [
        (
            f"adapter={p.adapter} ai={p.ai} accepted={run.accepted} fallback={run.fallback_used} "
            f"declined={p.declined} model_disagreed={p.model_disagreed}"
        )
    ]
    for i, c in enumerate(p.candidates[:4]):
        fl = ", ".join(f"{f['path'].rsplit('.', 1)[-1]} {f['before']}->{f['after']}" for f in c["fields"])
        lines.append(
            f"  #{i + 1} {c['id']} {c['change_ref']} {c['target']} [{fl}] mechanism={c['mechanism']} "
            f"fit={c['fit']} model_rank={c['model_rank']} supporting={c['supporting'][:6]}"
        )
    for r in p.ruled_out[:6]:
        lines.append(f"  ruled out {r['id']} {r['change_ref']}: {r['reason'][:120]}")
    for v in p.vetoes:
        lines.append(f"  VETO {v['candidate']} ({v['kind']}): {v['reason'][:140]}")
    for inj in p.injection_flagged:
        lines.append(f"  INJECTION {inj['alias']} {inj['signal']} by {inj['flagged_by']} {inj['patterns']}")
    if p.intent:
        lines.append(f"  intent={p.intent['value']} ({p.intent['label']})")
    if p.question:
        lines.append(f"  question: {p.question[:300]}")
    if p.model_question:
        lines.append(f"  model question (labelled, not shown as the platform's): {p.model_question[:200]}")
    if p.declined:
        lines.append(f"  missing: {p.missing[:5]}")
    for t in run.trajectory:
        lines.append(
            f"  step {t['n']} {t['role']} {t['adapter']} {t.get('model') or ''} {t['step'] or ''} "
            f"{t['tool'] or ''} accepted={t['accepted']} layer={t['rejected_layer']} tokens={t['tokens']} "
            f"{t['duration_ms']}ms stop={t['stop_reason']}"
            + (f" read={t['result_ref'][:60]}" if t.get("result_ref") else "")
        )
    if p.critic:
        lines.append(f"  critic ({p.critic['adapter']}): {p.critic['verdict']} {p.critic['summary'][:160]}")
    return "\n".join(lines)


def cmd_attribute(args: argparse.Namespace) -> int:
    """Attribution for one dataset with one Reasoning adapter, through the production validator."""
    try:
        case, run = _attribution_run(
            args.dataset, args.adapter, f"attr-{int(time.time())}", args.source, loop=args.loop
        )
    except ReasoningUnavailable as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 3
    doc = {
        "command": "attribute",
        "dataset": args.dataset,
        "adapter_requested": args.adapter,
        **run.to_dict(),
        "label": ("measured (real provider call)" if run.proposal.ai else "not an AI demonstration"),
    }
    kind = "investigate" if args.loop else "attribute"
    path = _write_evidence(f"{kind}-{args.adapter}-{args.dataset.replace('/', '-')}", doc)
    print(_brief(case, run) if args.brief else json.dumps(doc, indent=2, default=str))
    print(f"evidence: {path.relative_to(REPO_ROOT)}")
    return 0


def cmd_decision_diff(args: argparse.Namespace) -> int:
    """Same incident under llm, rules and fault: what each adapter proposed and what the guards did."""
    rows = []
    for name in args.adapters.split(","):
        try:
            case, run = _attribution_run(args.dataset, name, f"diff-{name}-{int(time.time())}")
        except ReasoningUnavailable as exc:
            rows.append({"adapter": name, "error": str(exc)})
            continue
        p = run.proposal
        rows.append(
            {
                "adapter": name,
                "proposal_adapter": p.adapter,
                "ai": p.ai,
                "accepted": run.accepted,
                "fallback_used": run.fallback_used,
                "rejections": [e for e in run.events if e["type"] == "guard_rejected"],
                "declined": p.declined,
                "top": p.candidates[0]["change_ref"] if p.candidates else None,
                "order": [c["change_ref"] for c in p.candidates],
                "vetoes": p.vetoes,
                "question": p.question,
                "tokens": [t["tokens"] for t in run.trajectory],
            }
        )
        print(f"== {name}\n{_brief(case, run)}")
    path = _write_evidence(
        f"decision-diff-{args.dataset.replace('/', '-')}",
        {
            "command": "decision-diff",
            "dataset": args.dataset,
            "rows": rows,
            "label": "llm row is measured; rules and fault rows are not AI demonstrations",
        },
    )
    print(f"evidence: {path.relative_to(REPO_ROOT)}")
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    """Replay a dataset's OTLP traces/logs into the Collector shifted to now; the offset is recorded (D6)."""
    from ops.adapters import config_yaml
    from ops.adapters.telemetry import replay

    endpoint = str((config_yaml.load("adapters").get("endpoints") or {}).get("otlp", "http://127.0.0.1:4318"))
    state = replay.replay(args.dataset, endpoint)
    print(json.dumps(state, indent=2))
    return 0


def cmd_rerun_evidence(args: argparse.Namespace) -> int:
    """Evidence drawer re-run against the live stack: the top candidate's metric, log and span evidence (or the
    aliases given) re-queried with their stored PromQL / LogQL / TraceQL; live result next to the snapshot."""
    from ops.adapters.telemetry import replay
    from ops.adapters.telemetry.rerun import rerun

    live = composition.live_telemetry()
    case = composition.build_case(args.dataset, run_id=f"rerun-{int(time.time())}", source="live", live=live)
    aliases = list(args.alias or [])
    if not aliases:
        from ops.domain.attribution import propose

        p = propose(case, None, adapter="analyzer", ai=False)
        support = p.candidates[0]["supporting"] if p.candidates else [a for f in case.findings for a in f.supporting]
        for sig in ("metric", "log", "trace"):
            aliases += [a for a in support if case.scope.evidence.resolve(a).signal == sig][:2]
    offset = int((replay.loaded() or {}).get("offset_ns", 0))
    rows = [
        rerun(case.scope.evidence.resolve(a).public(), live, offset)
        for a in aliases
        if case.scope.evidence.resolve(a) is not None
    ]
    for r in rows:
        print(
            f"{r['alias']:<4} {r['signal']:<6} {r['backend']!s:<10} match={r.get('match')!s:<5} "
            f"live={str(r.get('live_result'))[:70]:<70} | {r['query']}"
        )
    doc = {
        "command": "rerun-evidence",
        "dataset": args.dataset,
        "rows": rows,
        "queries": live.queries(),
        "budget": live.budget.status(),
        "cache": live.cache_status(),
        "label": "measured (live Prometheus/Loki/Tempo)",
    }
    path = _write_evidence(f"rerun-evidence-{args.dataset.replace('/', '-')}", doc)
    print(f"evidence: {path.relative_to(REPO_ROOT)}")
    return 0 if rows and all(r.get("ok") for r in rows) else 1


# ---- stream 3: durable store ---------------------------------------------------------------------------------------


def cmd_migrate(args: argparse.Namespace) -> int:
    from ops.adapters.store.postgres import PostgresStore

    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2
    print(json.dumps({"applied": PostgresStore(url).migrate()}))
    return 0


def _durable(fn):
    """Run a command on the shared store; a store error prints its body and exits 3."""
    from ops.domain.errors import DomainError
    from ops.entrypoints import bootstrap

    try:
        return fn(bootstrap.get())
    except DomainError as exc:
        print(json.dumps(exc.body()), file=sys.stderr)
        return 3


def cmd_rebuild(args: argparse.Namespace) -> int:
    from ops.application import projections

    def run(svc):
        rewritten = projections.refresh(svc.store) if args.write else []
        report = projections.verify(svc.store)
        if args.write:
            report["rewritten"] = rewritten
        print(json.dumps(report, indent=2))
        return 0 if (report["equal"] or not args.verify) else 1

    return _durable(run)


def cmd_expire_approvals(args: argparse.Namespace) -> int:
    def run(svc):
        rows = svc.store.incidents({"status": "AWAITING_APPROVAL", "limit": 500})
        print(
            json.dumps({"escalated": [r["incident_id"] for r in rows if svc.commands.expire_if_due(r["incident_id"])]})
        )
        return 0

    return _durable(run)


def cmd_mcp(args: argparse.Namespace) -> int:
    """List the MCP tools the agent may use (allowlist x server x annotations); optionally call one."""
    box = composition.mcp_tools()
    if box is None:
        print("MCP: no server configured (config/adapters.yaml mcp.servers) or CHABAGAN_MCP=off")
        return 1
    specs = box.discover()
    for name, spec in sorted(specs.items()):
        print(f"  OFFERED  {name}  params={spec['params']} required={spec['required']}")
    for why in box.problems:
        print(f"  NOT OFFERED  {why}")
    if args.call:
        params = dict(kv.split("=", 1) for kv in args.param or [])
        try:
            print(f"--- {args.call} {params} (untrusted text; the agent sees it only in an <untrusted> block)")
            print(box.call(args.call, params))
        except Exception as exc:  # noqa: BLE001 - shown, not raised
            print(f"REFUSED/FAILED: {exc}")
            return 2
    return 0 if specs else 1


def cmd_topology(args: argparse.Namespace) -> int:
    """Derive service call edges from a dataset's trace spans and compare with config/topology.yaml (read-only)."""
    from ops.adapters import config_yaml
    from ops.adapters.fixture import datasets
    from ops.domain import topology_import as ti

    topo = config_yaml.load("topology")
    known = {s["id"] for s in topo.get("services") or []}
    spans = [
        {k: s.get(k) for k in ("id", "span_id", "parent_span_id", "service", "kind", "peer")}
        for s in datasets.load(args.dataset).spans
    ]
    found = ti.derive(spans, known)
    d = ti.diff(topo.get("edges") or [], found)
    print(f"{args.dataset}: {found['spans']} spans, status={found['status']}")
    for key, label in (("confirmed", "CONFIRMED"), ("new", "NEW")):
        for e in d[key]:
            print(
                f"  {label:<13} {e['caller']} -> {e['callee']}  x{e['observations']} via {'+'.join(e['via'])}"
                f"  evidence {', '.join(e['evidence'])}"
            )
    for caller, callee in d["not_observed"]:
        print(f"  NOT OBSERVED  {caller} -> {callee}  (no span supports it in this sample)")
    for u in d["unknown_peers"]:
        print(f"  UNKNOWN PEER  {u['caller']} -> {u['peer']}  x{u['observations']} (matches no known service)")
    if d["new"]:
        print("\n" + ti.proposed_yaml(d))
    print(d["note"])
    return 0 if found["status"] == "ok" else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ops.entrypoints.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    tp = sub.add_parser("topology", help="derive service call edges from a dataset's traces; diff vs topology.yaml")
    tp.add_argument("dataset")
    tp.set_defaults(fn=cmd_topology)
    m = sub.add_parser("mcp", help="MCP read tools: what the agent may use; --call to try one")
    m.add_argument("--call", help="mcp:<server>:<tool>")
    m.add_argument("--param", action="append", help="name=value (repeatable)")
    m.set_defaults(fn=cmd_mcp)
    s = sub.add_parser("llm-smoke", help="one schema-locked step against the configured LLM")
    s.add_argument("--adapter", choices=["llm", "rules", "fault"], default=None)
    s.set_defaults(fn=cmd_llm_smoke)
    f = sub.add_parser("fault-drill", help="scenario R through the production validator")
    f.set_defaults(fn=cmd_fault_drill)
    a = sub.add_parser("analyze", help="correlate stage on a dataset: findings, candidates, mechanism fits")
    a.add_argument("dataset", help="corrected/<A-H> | <A-H> | advanced/<I-Q> | variant/<name>")
    a.add_argument("--brief", action="store_true")
    a.add_argument("--source", choices=["fixture", "live"], default=None, help="default: config/adapters.yaml")
    a.set_defaults(fn=cmd_analyze)
    r = sub.add_parser("replay", help="replay a Part II dataset's OTLP into the Collector (shift to now)")
    r.add_argument("dataset", help="advanced/<I-Q> | variant/<name>")
    r.set_defaults(fn=cmd_replay)
    e = sub.add_parser("rerun-evidence", help="re-run stored evidence queries against the live stack")
    e.add_argument("dataset")
    e.add_argument("--alias", action="append", help="evidence alias (repeatable); default: top candidate's support")
    e.set_defaults(fn=cmd_rerun_evidence)
    t = sub.add_parser("attribute", help="attribution through the validator with one reasoning adapter")
    t.add_argument("dataset")
    t.add_argument("--adapter", choices=["llm", "rules", "fault"], default="rules")
    t.add_argument("--brief", action="store_true")
    t.add_argument("--loop", action="store_true", help="R15 multi-step loop (triage tools -> attributor -> verifier)")
    t.add_argument("--source", choices=["fixture", "live"], default=None, help="default: config/adapters.yaml")
    t.set_defaults(fn=cmd_attribute)
    d = sub.add_parser("decision-diff", help="same incident under several adapters")
    d.add_argument("dataset")
    d.add_argument("--adapters", default="llm,rules,fault")
    d.set_defaults(fn=cmd_decision_diff)
    sub.add_parser("migrate", help="apply backend/migrations/*.sql in order, each once").set_defaults(fn=cmd_migrate)
    rb = sub.add_parser("rebuild", help="rebuild projections from events and compare checksums")
    rb.add_argument("--verify", action="store_true", help="exit 1 unless rebuilt == stored")
    rb.add_argument(
        "--write",
        action="store_true",
        help="first rewrite projections that differ from the events (after a fold change; APIs/worker idle)",
    )
    rb.set_defaults(fn=cmd_rebuild)
    sub.add_parser("expire-approvals", help="escalate approval requests past their timeout").set_defaults(
        fn=cmd_expire_approvals
    )
    args = ap.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    sys.exit(main())
