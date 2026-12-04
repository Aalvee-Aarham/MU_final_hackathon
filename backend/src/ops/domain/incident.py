"""Incident state as a pure fold over its event stream (Event Sourcing; plan.md §6, D13).

The events are the authority. Commands decide from fold(events); projections store the same fold, so a rebuild from
events must reproduce every projection byte for byte (checksum test). Every status change is carried in the event
payload as {"from", "to"} after lifecycle.check() approved it, so the fold never re-decides anything.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ops.domain.lifecycle import Status

# Only a real lifecycle Status may move the fold's status: non-lifecycle events also carry a "to" payload key with a
# different meaning (provider_fallback: the fallback model name), and one of those must never poison the fold
# (2026-12-04: an advanced/I run crashed with Status('openai/gpt-oss-120b')).
STATUS_VALUES = frozenset(s.value for s in Status)

HUMAN_DECISION_TYPES = frozenset(
    {
        "attribution_confirmed",
        "human_corrected",
        "approval_granted",
        "approval_rejected",
        "plan_edited",
        "severity_changed",
        "autonomy_changed",
        "takeover",
        "incident_resolved",
        "incident_reopened",
        "incident_resumed",
        "pr_reviewed",
    }
)


def empty(incident_id: str) -> dict[str, Any]:
    return {
        "incident_id": incident_id,
        "status": None,
        "severity": None,
        "service": None,
        "window": None,
        "decision_time": None,
        "opened_at": None,
        "context": {},
        "run_id": None,
        "recurrence_of": None,
        "recurrences": [],
        "autonomy": None,
        "agent_enabled": True,
        "version": 0,
        "attribution": {"proposals": [], "confirmed": None, "declined": None, "overridden_decline": None},
        "observed_changes": [],
        "plan": None,
        "plans": [],
        "approval_request": None,
        "approvals": [],
        "refusals": [],
        "executions": {},
        "replays": [],
        "verification": None,
        "verifications": [],
        "replans": 0,
        "sagas": {},
        "closure": None,
        "closures": [],
        "escalation": None,
        "evidence": None,
        "human_decisions": [],
        "indicator": None,
        "budget": None,
        "stage": None,
        "stage_status": None,
    }


def escalation_bundle(s: Mapping[str, Any]) -> dict[str, Any]:
    """Everything the human taking over needs, as known when the incident escalated (scenario H: "escalation with
    the full evidence bundle"). Built from folded state only, so a replay reproduces it exactly."""
    att = s["attribution"]
    return {
        "cause": att["confirmed"],
        "declined": att["declined"] or att.get("overridden_decline"),
        "evidence": s["evidence"],
        "plan": s["plan"],
        "executions": {k: {"status": v.get("status"), "receipt": v.get("receipt")} for k, v in s["executions"].items()},
        "verifications": list(s["verifications"]),
        "refusals": list(s["refusals"]),
    }


def apply(state: dict[str, Any], event: Mapping[str, Any]) -> dict[str, Any]:
    t, p = event["type"], event.get("payload") or {}
    at, actor = event.get("occurred_at"), event.get("actor")
    s = state
    if t == "incident_detected":
        s.update(
            service=p["service"],
            severity=p.get("severity"),
            window=p.get("window"),
            decision_time=p["decision_time"],
            opened_at=p["opened_at"],
            context=p.get("context") or {},
            run_id=p.get("run_id"),
            recurrence_of=p.get("recurrence_of"),
            autonomy=p["autonomy"],
        )
    elif t == "indicator_computed":
        s["indicator"] = p.get("indicator")
        s["budget"] = p.get("budget", s["budget"])
    elif t == "cause_attributed":
        s["attribution"]["proposals"].append({"candidates": p["candidates"], "by": actor, "at": at})
    elif t == "cause_declined":
        s["attribution"]["declined"] = {
            "reason": p.get("reason"),
            "missing": p.get("missing", []),
            "by": actor,
            "at": at,
        }
        if p.get("candidates"):  # unconfirmed analyzer candidates a human may still review (never auto-confirmed)
            s["attribution"]["proposals"].append(
                {"candidates": p["candidates"], "by": actor, "at": at, "declined": True}
            )
    elif t in ("attribution_confirmed", "human_corrected"):
        att = s["attribution"]
        att["confirmed"] = p["candidate"]
        # keep the analyzer's "why not" a human overrode: the escalation bundle (scenario H) must still show it
        att["overridden_decline"] = att["declined"] or att.get("overridden_decline")
        att["declined"] = None
    elif t == "change_observed":
        s["observed_changes"].append(p["change"])
    elif t in ("plan_proposed", "plan_edited"):
        plan = dict(p["plan"])
        plan.update(guard_results=p["guard_results"], combined=p["combined"])
        s["plan"] = plan
        s["plans"].append(
            {
                "plan_id": plan["plan_id"],
                "version": plan["version"],
                "digest": plan["digest"],
                "combined": p["combined"],
                "by": actor,
                "at": at,
                "kind": t,
            }
        )
        s["approval_request"] = None
    elif t == "approval_requested":
        s["approval_request"] = {
            "plan_id": p["plan_id"],
            "plan_digest": p["plan_digest"],
            "approver_role": p["approver_role"],
            "reasons": p.get("reasons", []),
            "requested_at": at,
            "expires_at": p["expires_at"],
        }
    elif t == "approval_granted":
        s["approvals"].append(
            {
                "approval_id": p["approval_id"],
                "approver": actor,
                "role": p["role"],
                "plan_digest": p["plan_digest"],
                "action_id": p.get("action_id"),
                "granted_at": at,
                "rationale": p.get("rationale"),
            }
        )
    elif t in ("approval_rejected", "approval_expired"):
        s["approval_request"] = None
    elif t in ("action_refused", "guard_rejected"):
        s["refusals"].append(
            {
                "type": t,
                "code": p.get("code"),
                "message": p.get("message"),
                "by": actor,
                "at": at,
                "command": p.get("command"),
            }
        )
    elif t == "action_accepted":
        s["executions"][p["action_id"]] = {
            "plan_id": p["plan_id"],
            "action_digest": p["action_digest"],
            "idempotency_key": p["idempotency_key"],
            "status": "queued",
            "accepted_at": at,
            "by": actor,
            "receipt": None,
        }
    elif t == "action_replayed":
        s["replays"].append(
            {"idempotency_key": p.get("idempotency_key"), "command": p.get("command"), "by": actor, "at": at}
        )
    elif t == "action_executed":
        ex = s["executions"].get(p["action_id"])
        if ex is not None:
            ex.update(status=p["outcome"], receipt=p.get("receipt"), executed_at=at)
    elif t in ("saga_step", "saga_compensated"):
        saga = s["sagas"].setdefault(p["action_id"], {"steps": [], "status": "running", "pr": None})
        saga["steps"].append(
            {
                "step": p["step"],
                "status": p.get("status"),
                "receipt": p.get("receipt"),
                "by": actor,
                "at": at,
                "compensation": t == "saga_compensated",
            }
        )
        if p.get("pr"):
            saga["pr"] = {**(saga["pr"] or {}), **p["pr"]}
        if p.get("saga_status"):
            saga["status"] = p["saga_status"]
    elif t == "pr_reviewed":
        saga = s["sagas"].setdefault(p["action_id"], {"steps": [], "status": "running", "pr": None})
        saga["review"] = {"decision": p["decision"], "diff_digest": p["diff_digest"], "by": actor, "at": at}
    elif t == "recovery_verified":
        s["verification"] = p["verification"]
        s["verifications"].append(p["verification"])
    elif t in ("verification_failed", "verification_pending"):
        s["verification"] = None
        if p.get("verification"):
            s["verifications"].append(p["verification"])
        if p.get("to") == "PLANNING":
            s["replans"] += 1
    elif t == "incident_resolved":
        s["closure"] = p["closure"]
        s["closures"].append(p["closure"])
    elif t == "incident_reopened":
        s["closure"] = None
        s["verification"] = None
    elif t == "evidence_collected":
        s["evidence"] = {
            "records": [
                {"alias": r.get("alias"), "signal": r.get("signal"), "summary": r.get("summary")}
                for r in p.get("records") or []
            ],
            "findings": list(p.get("findings") or []),
            "sources_searched": dict(p.get("sources_searched") or {}),
        }
    elif t == "incident_escalated":
        s["escalation"] = {"reason": p.get("reason"), "by": actor, "at": at, "evidence_bundle": escalation_bundle(s)}
    elif t == "severity_changed":
        s["severity"] = p["after"]
    elif t == "autonomy_changed":
        s["autonomy"] = p["after"]
    elif t == "takeover":
        s["agent_enabled"] = False
    elif t == "recurrence_linked":
        if p.get("new_incident_id"):
            s["recurrences"].append(p["new_incident_id"])
    elif t in ("stage_started", "stage_completed", "stage_stopped"):
        s["stage"], s["stage_status"] = p.get("stage"), t.removeprefix("stage_")
    to = p.get("to")
    if to is not None and to in STATUS_VALUES:  # a non-Status "to" (e.g. a fallback model name) is not a transition
        s["status"] = to
    if t in HUMAN_DECISION_TYPES:
        s["human_decisions"].append({"type": t, "actor": actor, "at": at, "rationale": p.get("rationale")})
    s["version"] = event.get("version", s["version"] + 1)
    return s


def fold(incident_id: str, events: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    state = empty(incident_id)
    for e in events:
        apply(state, e)
    return state
