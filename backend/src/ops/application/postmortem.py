"""Blameless postmortem draft (roadmap #7; template from .claude/skills/sre-postmortem-templates), rendered from the
incident's event stream and folded document only. No free text is invented: every fact comes from a recorded event or
change record, and anything the log cannot support is `[TBD]` and listed under open questions. Blameless: the change
author is never named, and e-mail addresses anywhere in recorded text are redacted. Times are the recorded event times
(the incident's decision clock, which is replay time for replayed data), shown in UTC and BST. Unknown is never 0."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from ops.domain.capabilities import HUMAN_ROLES

BST = timezone(timedelta(hours=6), "BST")
TBD = "[TBD]"
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_NOISE = frozenset({"agent_step", "evidence_collected", "attribution_detail"})  # same filter as the PIR timeline

Event = Mapping[str, Any]


def _clean(text: Any, limit: int = 200) -> str:
    s = _EMAIL.sub("[author]", " ".join(str(text).split()))
    return (s[: limit - 1] + "…" if len(s) > limit else s).replace("|", "/")


def _dt(iso: str | None) -> datetime | None:
    return datetime.fromisoformat(iso) if iso else None


def _utc(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _bst(t: datetime) -> str:
    return t.astimezone(BST).strftime("%Y-%m-%d %H:%M:%S BST")


def _span(a: datetime | None, b: datetime | None) -> str:
    return "unknown" if a is None or b is None else f"{round((b - a).total_seconds() / 60)} min"


def _first(events: Sequence[Event], *types: str) -> Event | None:
    return next((e for e in events if e["type"] in types), None)


def _last(events: Sequence[Event], *types: str) -> Event | None:
    return next((e for e in reversed(events) if e["type"] in types), None)


def _at(e: Event | None) -> datetime | None:
    return _dt(e["occurred_at"]) if e else None


def _obj(target: Mapping[str, Any] | None) -> str:
    return f"{target.get('kind')}/{target.get('name')}" if target else "unknown target"


def render(
    doc: Mapping[str, Any],
    events: Sequence[Event],
    owner: str | None,
    coverage: Mapping[str, Any] | None = None,
) -> str:
    """`coverage`: domain.coverage.assess() for the confirmed cause; a possible second fault is never left out."""
    iid, status, sev, svc = doc["incident_id"], doc.get("status"), doc.get("severity"), doc.get("service")
    resolved = status == "RESOLVED"
    att = doc.get("attribution") or {}
    cause = att.get("confirmed")
    changes = list((cause or {}).get("changes") or [])
    confirm = _last(events, "attribution_confirmed", "human_corrected")
    ver = doc.get("verification") or (doc.get("verifications") or [None])[-1]

    detected = _at(_first(events, "incident_detected")) or _dt(doc.get("decision_time"))
    first_human = _at(next((e for e in events if e.get("role") in HUMAN_ROLES), None))
    verified = _at(_first(events, "recovery_verified"))
    closed = _at(_last(events, "incident_resolved")) if resolved else None
    synced = min((t for c in changes if (t := _dt(c.get("synced_at")))), default=None)

    # ---- timeline: recorded events plus the cause's change records, one UTC order ---------------------------------
    rows: list[tuple[datetime, str, str, str, str]] = []
    for c in changes:
        for key, what in (("committed_at", "committed"), ("merged_at", "merged"), ("synced_at", "synced")):
            if t := _dt(c.get(key)):
                who = f"{c.get('principal_kind') or 'unknown'} change"
                rows.append(
                    (
                        t,
                        f"change {what}",
                        who,
                        f"{c.get('field')} on {_obj(c.get('target'))}",
                        f"change record {c.get('commit') or 'unknown'}",
                    )
                )
    for e in events:
        if e["type"] in _NOISE:
            continue
        p = e.get("payload") or {}
        move = f"{p['from'] or '∅'} → {p['to']}" if p.get("to") and "from" in p else ""
        note = _clean(p.get("rationale") or p.get("reason") or "", 140)
        rows.append(
            (
                _dt(e["occurred_at"]),
                e["type"],
                f"{e['actor']} ({e['role']})",
                " · ".join(x for x in (move, note) if x),
                "event log",
            )
        )
    rows.sort(key=lambda r: r[0])  # stable: same-instant events keep log order

    # ---- facts reused by several sections -------------------------------------------------------------------------
    executed = [e["payload"] for e in events if e["type"] == "action_executed"]
    refusals = [e["payload"] for e in events if e["type"] in ("action_refused", "guard_rejected")]
    failed = [e["payload"] for e in events if e["type"] == "verification_failed"]
    injections = [e["payload"] for e in events if e["type"] == "injection_flagged"]
    corrections = [e["payload"] for e in events if e["type"] == "human_corrected"]
    escalated = _last(events, "incident_escalated")
    approvals = doc.get("approvals") or []
    guard_holds = [
        r
        for e in events
        if e["type"] == "plan_proposed"
        for g in (e["payload"].get("guard_results") or [])
        for r in g.get("results") or []
        if r.get("outcome") != "PASS"
    ]
    indicator = doc.get("indicator")
    simulated = bool(ver and ver.get("provenance") == "simulated")

    out: list[str] = [
        f"# Postmortem: {iid} — {svc} {sev}",
        "",
        f"**Status:** DRAFT, not published · generated from the event log, no free text invented · incident {status}"
        + ("" if resolved else " (not resolved)"),
        f"**Date:** {_utc(detected)[:10] if detected else TBD}",
        f"**Severity:** {sev}",
        f"**Incident Commander (IC):** {TBD}",
        "",
        "Times are recorded event times on the incident's decision clock (replay time for replayed data).",
        "",
        "## 1. Summary",
        "",
    ]
    summary = [f"{svc} {sev} incident {iid}, detected {_utc(detected) if detected else 'at an unknown time'}."]
    if cause:
        summary.append(
            f"Cause confirmed by {confirm['actor'] if confirm else 'a human'}: {cause.get('mechanism')} on "
            f"{_obj(cause.get('target'))}."
        )
    elif att.get("declined"):
        summary.append(f"No cause confirmed; the analyzer declined: {_clean(att['declined'].get('reason'))}.")
    else:
        summary.append("No cause confirmed.")
    for p in executed:
        summary.append(f"Action {p.get('action_id')}: {p.get('outcome')}.")
    if ver:
        summary.append(
            f"Verification: cause removed={ver.get('cause_removed')}, symptom resolved={ver.get('symptom_resolved')}, "
            f"hold={ver.get('hold')} ({ver.get('provenance')} data)."
        )
    if escalated:
        summary.append(f"Escalated: {_clean(escalated['payload'].get('reason') or 'no reason recorded')}.")
    closure = doc.get("closure")
    summary.append(
        f"Closed by {closure['actor']}: {_clean(closure.get('rationale'))}."
        if resolved and closure
        else f"Status {status}: not resolved."
    )
    out += [" ".join(summary), "", "## 2. Impact", ""]
    win = doc.get("window") or {}
    impact = (
        ", ".join(f"{k}={v}" for k, v in indicator.items() if not isinstance(v, dict | list))
        if isinstance(indicator, dict)
        else f"{TBD} (no indicator recorded)"
    )
    out += [
        f"- **User impact:** {impact}",
        "- **Observed window:** "
        + " → ".join(_utc(t) if (t := _dt(win.get(k))) else "unknown" for k in ("start", "end")),
        f"- **Duration (detection → human closure):** {_span(detected, closed)}",
        f"- **TTD (cause change synced → detection):** {_span(synced, detected)}",
        f"- **TTA (detection → first human decision):** {_span(detected, first_human)}",
        f"- **TTM (detection → verified recovery):** {_span(detected, verified)}",
        f"- **SLO impact:** {TBD} (error budget spent is not in the record)",
        "",
        "## 3. Timeline (UTC)",
        "",
        "Sources: incident event log, change records of the confirmed cause.",
        "",
        "| UTC | BST | Event | Who | Detail | Source |",
        "|---|---|---|---|---|---|",
    ]
    out += [f"| {_utc(t)} | {_bst(t)} | {kind} | {who} | {detail} | {src} |" for t, kind, who, detail, src in rows]
    out += ["", "## 4. Root cause", ""]
    if cause:
        out.append(f"- **Mechanism:** {cause.get('mechanism')}")
        tgt = cause.get("target") or {}
        out.append(f"- **Target:** {_obj(tgt)} ({tgt.get('repository', 'unknown repo')}/{tgt.get('path', '?')})")
        if confirm:
            out.append(
                f"- **Confirmed by:** {confirm['actor']} ({confirm['role']}): {_clean(confirm['payload'].get('rationale'))}"
            )
        out += ["- **Changes:**"] + [
            f"  - {c.get('field')}: {c.get('previous')} → {c.get('current')} (commit {c.get('commit') or 'unknown'}, "
            f"{c.get('principal_kind') or 'unknown'} change)"
            for c in changes
        ]
    else:
        out.append("- No cause confirmed by a human.")
    if coverage:
        label = {"possible_second_fault": "**Possible second fault:**", "explained": "**Coverage:**"}.get(
            str(coverage.get("status")), "**Coverage (unknown):**"
        )
        out.append(f"- {label} {_clean(coverage.get('note'), 300)}")
    out += [
        f"- **Five whys:** {TBD} (for the review meeting)",
        "",
        "## 5. What went well?",
        "",
        f"- {TBD} (for the review meeting)",
    ]
    safety = (
        [f"Guard {r.get('guard')}: {r.get('outcome')}, {_clean(r.get('reason'), 160)}" for r in guard_holds]
        + [
            f"Approved exact plan digest {a.get('plan_digest', '')[:12]} by {a.get('approver')} ({a.get('role')})"
            for a in approvals
        ]
        + [
            f"Refused: {r.get('code') or r.get('layer')}, {_clean(r.get('reason') or r.get('message'), 160)}"
            for r in refusals
        ]
        + [f"Verification held the incident open: {_clean(p.get('reason'), 160)}" for p in failed]
        + [f"Injection flagged as data: {_clean(p.get('alias') or p, 80)}" for p in injections]
    )
    if safety:
        out += ["", "Recorded safety checks the review can use:", ""] + [f"- {s}" for s in safety]
    out += ["", "## 6. Where did we get lucky?", "", f"- {TBD} (for the review meeting)", "", "## 7. Action items", ""]
    change = "Review the change path for {} ({}: {} → {})"
    items: list[tuple[str, str]] = [
        (change.format(_obj(c.get("target")), c.get("field"), c.get("previous"), c.get("current")), "Prevent")
        for c in changes
    ]
    items += [
        (f"Review refusal {r.get('code') or r.get('layer')}: {_clean(r.get('reason'), 120)}", "Prevent")
        for r in refusals
    ]
    items += [(f"Find why verification failed: {_clean(p.get('reason'), 120)}", "Mitigate") for p in failed]
    if escalated:
        items.append((f"Finish escalated work: {_clean(escalated['payload'].get('reason'), 120)}", "Mitigate"))
    items += [
        (f"Remove instruction-like text at its source ({_clean(p.get('alias') or '?', 40)})", "Detect")
        for p in injections
    ]
    items += [
        (f"Teach detection the corrected cause ({_clean(p.get('key') or p.get('correction_id'), 60)})", "Detect")
        for p in corrections
    ]
    who = owner or TBD
    out += ["| Action | Type | Owner | Due date | Ticket | Status |", "|---|---|---|---|---|---|"]
    out += [f"| {a} | {t} | {who} | {TBD} | {TBD} | Open |" for a, t in items] or [
        f"| {TBD} | {TBD} | {who} | {TBD} | {TBD} | Open |"
    ]
    questions = []
    if coverage and coverage.get("status") == "possible_second_fault":
        questions.append(f"Possible second fault: {_clean(coverage.get('note'), 300)}")
    if not resolved:
        questions.append(f"Incident is {status}, not resolved: this draft is incomplete until a human closes it.")
    questions.append("Incident commander is not recorded.")
    if not isinstance(indicator, dict):
        questions.append("User impact and SLO budget spent are not in the record.")
    questions.append(
        "Impact start is not recorded; TTD is measured from the cause change sync."
        if synced
        else "TTD unknown: no cause change recorded."
    )
    if simulated:
        questions.append("Post-action data is simulated (labelled); confirm recovery against real telemetry.")
    questions += [
        "Five whys, what went well and where we got lucky: complete in the review meeting.",
        "Every action item needs an owner, a due date and a ticket before this is published.",
    ]
    out += ["", "## Open questions", ""] + [f"- {q}" for q in questions]
    return "\n".join(out) + "\n"
