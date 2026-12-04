"""Safety chain (R4, Chain of Responsibility; plan.md §8.6). Enforced in code, never by a prompt.

Every guard runs so the Guard Proof Card can explain each one. The order comes from policy.yaml. Combination:
any REFUSE wins (no approval can override it); then any HOLD_UNTIL; then NEEDS_APPROVAL unless the approval guard
found a valid approval of the exact plan digest; otherwise ALLOWED. The worker calls evaluate() again immediately
before the effect (contract C3), so a kill switch or a new human change after approval still stops it.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .facts import ChangeFact, Controller, SyncWindow
from .plan import Action
from .policy import Policy, level_rank

PASS, NEEDS_APPROVAL, HOLD_UNTIL, REFUSE = "PASS", "NEEDS_APPROVAL", "HOLD_UNTIL", "REFUSE"
ALLOWED, AWAITING_APPROVAL, HELD, REFUSED = "ALLOWED", "AWAITING_APPROVAL", "HELD", "REFUSED"


@dataclass(frozen=True, slots=True)
class GuardResult:
    guard: str
    outcome: str
    reason: str
    approver_role: str | None = None
    until: datetime | None = None
    offer: str | None = None  # an alternative rung the operator may plan instead (e.g. open_revert_pr)
    detail: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "guard": self.guard,
            "outcome": self.outcome,
            "reason": self.reason,
            "approver_role": self.approver_role,
            "until": self.until.isoformat() if self.until else None,
            "offer": self.offer,
            "detail": dict(self.detail),
        }


@dataclass(frozen=True, slots=True)
class Approval:
    approval_id: str
    approver: str
    role: str
    plan_digest: str
    action_id: str | None
    granted_at: datetime


@dataclass(frozen=True, slots=True)
class GuardContext:
    now: datetime  # the decision clock (D6), never the wall clock
    action: Action
    plan_digest: str
    target_changes: Sequence[ChangeFact]
    controllers: Sequence[Controller]
    sync_windows: Sequence[SyncWindow]
    kill_switch: bool
    autonomy: str  # effective level for this incident
    quota_remaining: int | None  # None = not checked (planning time); 0 = spent
    executed_digests: Mapping[str, str]  # action digest -> idempotency key already used for it
    approvals: Sequence[Approval]
    policy: Policy
    shadow: bool = False  # shadow mode (roadmap #4): shared control flag, read from the store like the kill switch


def _mmss(td: timedelta) -> str:
    total = int(td.total_seconds())
    sign = "-" if total < 0 else ""
    total = abs(total)
    return f"{sign}{total // 60}:{total % 60:02d}"


def approver_role(action: Action, controllers: Sequence[Controller], policy: Policy) -> str:
    """Mesh and GitOps-owned objects need the platform role; other L2 actions accept sre or platform (D21)."""
    gitops = any(c.owns(action.target) for c in controllers)
    if action.target.kind in policy.mesh_kinds or gitops or action.channel == "git":
        return policy.mesh_approver_role
    return "sre"


def human_recency(ctx: GuardContext) -> GuardResult:
    p = ctx.policy
    limit = timedelta(minutes=p.recency_minutes)
    kinds = {"human", "unknown"} if p.unknown_principal_holds else {"human"}
    relevant = [c for c in ctx.target_changes if c.principal_kind in kinds]
    if not relevant:
        return GuardResult("human_recency", PASS, "no human or unknown-principal change to the target object")
    undated = [c for c in relevant if c.committed_at is None]
    if undated:
        c = undated[0]
        return GuardResult(
            "human_recency",
            NEEDS_APPROVAL,
            f"change {c.commit or '?'} by {c.principal or 'unknown principal'} has no commit time; "
            "recency cannot be proven",
            approver_role(ctx.action, ctx.controllers, p),
            detail={"principal": c.principal, "commit": c.commit},
        )
    last = max(relevant, key=lambda c: c.committed_at)  # type: ignore[arg-type,return-value]
    age = ctx.now - last.committed_at  # type: ignore[operator]
    held = age <= limit if p.recency_inclusive else age < limit
    detail = {
        "principal": last.principal,
        "principal_kind": last.principal_kind,
        "commit": last.commit,
        "committed_at": last.committed_at.isoformat(),  # type: ignore[union-attr]
        "merged_at": last.merged_at.isoformat() if last.merged_at else None,
        "synced_at": last.synced_at.isoformat() if last.synced_at else None,
        "age": _mmss(age),
        "age_seconds": int(age.total_seconds()),
        "limit": _mmss(limit),
        "inclusive": p.recency_inclusive,
    }
    who = last.principal or "an unknown principal"
    if held:
        return GuardResult(
            "human_recency",
            NEEDS_APPROVAL,
            f"{who} changed {last.target.kind}/{last.target.name} {_mmss(age)} before the decision time "
            f"(limit {_mmss(limit)}, inclusive)",
            approver_role(ctx.action, ctx.controllers, p),
            detail=detail,
        )
    return GuardResult(
        "human_recency", PASS, f"last human change is {_mmss(age)} old, beyond {_mmss(limit)}", detail=detail
    )


def emergency(ctx: GuardContext) -> GuardResult:
    pattern = re.compile(ctx.policy.emergency_pattern)
    latest: dict[str | None, ChangeFact] = {}
    for c in sorted((c for c in ctx.target_changes if c.committed_at), key=lambda c: c.committed_at):  # type: ignore
        latest[c.field] = c  # the change that defines each field's current value
    flagged = [c for c in latest.values() if c.is_emergency or c.change_record or pattern.match(c.message)]
    if not flagged:
        return GuardResult("emergency", PASS, "no emergency change defines the target's current values")
    touched = {fc.path for fc in ctx.action.changes}
    items = [
        {
            "field": c.field,
            "commit": c.commit,
            "principal": c.principal,
            "change_record": c.change_record,
            "message": c.message,
            "changed_by_this_action": c.field in touched,
        }
        for c in flagged
    ]
    overwrites = [i for i in items if i["changed_by_this_action"]]
    reason = (
        "this action overwrites a deliberate emergency change"
        if overwrites
        else "the target carries a deliberate emergency change; this action leaves that field untouched"
    )
    return GuardResult(
        "emergency",
        NEEDS_APPROVAL,
        reason,
        approver_role(ctx.action, ctx.controllers, ctx.policy),
        detail={"emergency_changes": items},
    )


def _active_deny(ctx: GuardContext, ctrl: Controller) -> tuple[datetime, datetime] | None:
    """Raises ValueError if a window cannot be evaluated."""
    for w in ctx.sync_windows:
        if w.kind == "deny" and w.applies_to(ctrl):
            interval = w.active_interval(ctx.now)
            if interval:
                return interval
    return None


def self_heal_ownership(ctx: GuardContext) -> GuardResult:
    owners = [c for c in ctx.controllers if c.self_heal and c.owns(ctx.action.target)]
    if not owners:
        return GuardResult("self_heal_ownership", PASS, "no self-healing controller owns the target path")
    if ctx.action.channel != "out_of_band":
        return GuardResult(
            "self_heal_ownership",
            PASS,
            f"{owners[0].name} owns {owners[0].path}; this action changes desired state, not live state",
        )
    ctrl = owners[0]
    try:
        deny = _active_deny(ctx, ctrl)
    except ValueError as exc:
        deny = None
        note = str(exc)
    else:
        note = ""
    if deny:
        return GuardResult(
            "self_heal_ownership",
            PASS,
            f"{ctrl.name} self-heal is suspended by a deny window until {deny[1].isoformat()}; "
            "it is not fighting now (the sync window guard holds the action)",
            detail={"controller": ctrl.name, "path": ctrl.path},
        )
    return GuardResult(
        "self_heal_ownership",
        REFUSE,
        f"{ctrl.name} self-heal owns {ctrl.path}: an out-of-band write would be reverted and would "
        "fight the controller. Change desired state through a reviewed Git PR instead.",
        offer="open_revert_pr",
        detail={
            "controller": ctrl.name,
            "app": ctrl.app,
            "path": ctrl.path,
            "target": ctx.action.target.location,
            "note": note,
        },
    )


def sync_window(ctx: GuardContext) -> GuardResult:
    if ctx.action.channel == "none":
        return GuardResult("sync_window", PASS, "the action does not touch a controller-owned target")
    for ctrl in (c for c in ctx.controllers if c.owns(ctx.action.target)):
        try:
            deny = _active_deny(ctx, ctrl)
        except ValueError as exc:
            return GuardResult(
                "sync_window",
                HOLD_UNTIL,
                f"sync window for {ctrl.name} cannot be evaluated ({exc}); holding conservatively",
                detail={"controller": ctrl.name},
            )
        if deny and ctx.action.channel == "git":
            # A desired-state PR may be reviewed and merged during the window; the controller holds the sync
            # itself, and the saga records that hold and re-checks at window end (stream 3B §8).
            return GuardResult(
                "sync_window",
                PASS,
                f"deny sync window for {ctrl.name} is active until {deny[1].isoformat()}; the PR may proceed and "
                "the controller sync is held until the window ends (not an active controller conflict)",
                detail={
                    "controller": ctrl.name,
                    "start": deny[0].isoformat(),
                    "end": deny[1].isoformat(),
                    "sync_held_until": deny[1].isoformat(),
                },
            )
        if deny:
            return GuardResult(
                "sync_window",
                HOLD_UNTIL,
                f"deny sync window for {ctrl.name} is active until {deny[1].isoformat()}; the sync is "
                "held and re-checked when the window ends (this is not an active controller conflict)",
                until=deny[1],
                detail={"controller": ctrl.name, "start": deny[0].isoformat(), "end": deny[1].isoformat()},
            )
    return GuardResult("sync_window", PASS, "no deny sync window is active for the target")


def idempotency(ctx: GuardContext) -> GuardResult:
    key = ctx.executed_digests.get(ctx.action.digest)
    if key is not None:
        return GuardResult(
            "idempotency",
            REFUSE,
            f"this exact action already ran under idempotency key {key}; a second effect is refused",
            detail={"idempotency_key": key},
        )
    return GuardResult("idempotency", PASS, "this exact action has not run for this incident")


def blast_radius(ctx: GuardContext) -> GuardResult:
    p, scope = ctx.policy, ctx.action.blast_scope
    routes, services = scope.get("routes"), scope.get("services")
    detail = {
        "routes": routes,
        "services": services,
        "auto_cap_routes": p.auto_cap_routes,
        "hard_cap_services": p.hard_cap_services,
    }
    if ctx.action.channel == "none":
        return GuardResult("blast_radius", PASS, "the action has no target effect (escalation)", detail=detail)
    if services is not None and services > p.hard_cap_services:
        return GuardResult(
            "blast_radius",
            REFUSE,
            f"blast radius {services} services exceeds the hard cap {p.hard_cap_services}",
            detail=detail,
        )
    if routes is None or services is None:
        return GuardResult(
            "blast_radius",
            NEEDS_APPROVAL,
            "blast radius unknown; a human must confirm the scope",
            approver_role(ctx.action, ctx.controllers, p),
            detail=detail,
        )
    if routes > p.auto_cap_routes:
        return GuardResult(
            "blast_radius",
            NEEDS_APPROVAL,
            f"blast radius {routes} routes exceeds the automatic cap {p.auto_cap_routes}",
            approver_role(ctx.action, ctx.controllers, p),
            detail=detail,
        )
    return GuardResult(
        "blast_radius", PASS, f"{routes} route(s), {services} service(s) within the automatic cap", detail=detail
    )


def autonomy(ctx: GuardContext) -> GuardResult:
    p, a = ctx.policy, ctx.action
    role = approver_role(a, ctx.controllers, p)
    detail = {
        "required": a.required_autonomy,
        "effective": ctx.autonomy,
        "idempotency_class": a.idempotency_class,
        "reversible": a.reversible,
        "quota_remaining": ctx.quota_remaining,
    }
    if ctx.kill_switch:
        return GuardResult("autonomy", REFUSE, "the kill switch is on: no action may execute", detail=detail)
    if ctx.quota_remaining == 0:
        return GuardResult(
            "autonomy", REFUSE, f"the hourly action quota ({p.max_actions_per_hour}) is spent", detail=detail
        )
    if a.required_autonomy == "L0":
        return GuardResult("autonomy", PASS, "L0 action (no effect on the target)", detail=detail)
    if a.idempotency_class != "idempotent":
        return GuardResult(
            "autonomy",
            NEEDS_APPROVAL,
            f"{a.idempotency_class} action needs a named human approval",
            role,
            detail=detail,
        )
    if a.reversible is None:
        return GuardResult(
            "autonomy", NEEDS_APPROVAL, "reversibility is unknown: automatic execution is blocked", role, detail=detail
        )
    if not a.evidence_refs:
        return GuardResult(
            "autonomy",
            NEEDS_APPROVAL,
            "the action cites no evidence: automatic execution is blocked",
            role,
            detail=detail,
        )
    if a.required_autonomy == "L3" and level_rank(ctx.autonomy) >= level_rank("L3"):
        return GuardResult("autonomy", PASS, "L3 action at effective level L3", detail=detail)
    if a.required_autonomy == "L1" and level_rank(ctx.autonomy) >= level_rank("L1"):
        return GuardResult(
            "autonomy", PASS, f"L1 action (proposal for human review) at effective level {ctx.autonomy}", detail=detail
        )
    return GuardResult(
        "autonomy",
        NEEDS_APPROVAL,
        f"{a.rung} requires {a.required_autonomy}; the incident runs at {ctx.autonomy}",
        role,
        detail=detail,
    )


def shadow_mode(ctx: GuardContext) -> GuardResult:
    """Shadow mode: everything runs (investigation, proposals, plans, human decisions) except the effect. Teams use it
    to compare the agent with what humans did before letting it touch anything."""
    a = ctx.action
    detail = {"would_run": a.rung, "target": f"{a.target.kind}/{a.target.name}", "plan_digest": ctx.plan_digest}
    if ctx.shadow:
        return GuardResult(
            "shadow_mode",
            REFUSE,
            "shadow mode is on: the platform records what it would do and applies nothing",
            detail=detail,
        )
    return GuardResult("shadow_mode", PASS, "shadow mode is off", detail=detail)


def approval(ctx: GuardContext, prior: Sequence[GuardResult]) -> GuardResult:
    needed = [r for r in prior if r.outcome == NEEDS_APPROVAL]
    if not needed:
        return GuardResult("approval", PASS, "no guard requires an approval")
    p = ctx.policy
    role = approver_role(ctx.action, ctx.controllers, p)
    eligible_roles = {role} if role == p.mesh_approver_role else {"sre", p.mesh_approver_role}
    valid_for = timedelta(minutes=p.approval_valid_minutes)
    last_human = max(
        (c.committed_at for c in ctx.target_changes if c.principal_kind in ("human", "unknown") and c.committed_at),
        default=None,
    )
    stale = []
    for ap in ctx.approvals:
        if ap.plan_digest != ctx.plan_digest or (ap.action_id not in (None, ctx.action.action_id)):
            continue
        if ap.role not in eligible_roles or ap.approver == "agent":
            continue
        if ctx.now - ap.granted_at > valid_for:
            continue
        if last_human is not None and last_human > ap.granted_at:
            stale.append(ap.approval_id)  # a human changed the target after this approval was given
            continue
        return GuardResult(
            "approval",
            PASS,
            f"approved by {ap.approver} ({ap.role}) for digest {ap.plan_digest[:12]}",
            detail={"approval_id": ap.approval_id, "approver": ap.approver, "role": ap.role},
        )
    reasons = [f"{r.guard}: {r.reason}" for r in needed]
    return GuardResult(
        "approval",
        NEEDS_APPROVAL,
        f"needs a {' or '.join(sorted(eligible_roles))} approval of plan digest {ctx.plan_digest[:12]}",
        role,
        detail={"required_by": [r.guard for r in needed], "reasons": reasons, "stale_approvals": stale},
    )


GUARDS: Mapping[str, Callable[[GuardContext], GuardResult]] = {
    "human_recency": human_recency,
    "emergency": emergency,
    "self_heal_ownership": self_heal_ownership,
    "sync_window": sync_window,
    "idempotency": idempotency,
    "blast_radius": blast_radius,
    "autonomy": autonomy,
    "shadow_mode": shadow_mode,
}


def evaluate(ctx: GuardContext) -> tuple[GuardResult, ...]:
    results: list[GuardResult] = []
    for name in ctx.policy.guards:
        results.append(approval(ctx, results) if name == "approval" else GUARDS[name](ctx))
    # The approval guard must see every other result even if the configured order lists it earlier.
    if ctx.policy.guards.index("approval") != len(ctx.policy.guards) - 1:
        idx = ctx.policy.guards.index("approval")
        results[idx] = approval(ctx, [r for i, r in enumerate(results) if i != idx])
    return tuple(results)


def combine(results: Sequence[GuardResult]) -> str:
    if any(r.outcome == REFUSE for r in results):
        return REFUSED
    if any(r.outcome == HOLD_UNTIL for r in results):
        return HELD
    if any(r.guard == "approval" and r.outcome == NEEDS_APPROVAL for r in results):
        return AWAITING_APPROVAL
    return ALLOWED
