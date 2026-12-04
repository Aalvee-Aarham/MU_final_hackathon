"""Recovery ladder planner (R4, plan.md §8.6). Picks the least invasive rung valid for the mechanism and records
why every lower rung was skipped. It never proposes restarting a healthy caller: the target always comes from the
confirmed cause, not from the service that shows the errors."""

from __future__ import annotations

from collections.abc import Iterable

from .facts import Candidate
from .plan import Action, FieldChange, Plan, Skipped, Target
from .policy import Policy

# Quarantine takes one crashing replica out of its Service's endpoints (the pod keeps running for diagnosis).
POD_SERVING = "endpoints.serving"


def choose_rung(mechanism: str, policy: Policy, forced: str | None = None) -> tuple[str, tuple[Skipped, ...]]:
    mech = policy.mechanisms.get(mechanism) or policy.mechanisms["unknown"]
    skipped: list[Skipped] = []
    for rung in policy.ladder:
        if forced is not None:
            if rung.name == forced:
                return rung.name, tuple(skipped)
            skipped.append(Skipped(rung.name, f"not chosen: a human selected {forced}"))
            continue
        if rung.name in mech.valid:
            return rung.name, tuple(skipped)
        reason = mech.skip.get(rung.name) or f"not valid for mechanism {mech.name} (policy.yaml mechanisms)"
        skipped.append(Skipped(rung.name, reason))
    raise ValueError(f"rung {forced!r} is not on the ladder")


def _cause_fields(candidate: Candidate) -> tuple[FieldChange, ...]:
    """One field change per distinct field of the cause commit(s), restoring the previous value."""
    seen: dict[str, FieldChange] = {}
    for c in candidate.changes:
        if c.field and c.target.object_key == candidate.target.object_key:
            seen[c.field] = FieldChange(c.field, expected_current=c.current, desired=c.previous)
    return tuple(seen.values())


def _undo(changes: Iterable[FieldChange]) -> tuple[FieldChange, ...]:
    return tuple(FieldChange(c.path, expected_current=c.desired, desired=c.expected_current) for c in changes)


def build_action(incident_id: str, plan_version: int, rung_name: str, candidate: Candidate, policy: Policy) -> Action:
    rung = policy.rung(rung_name)
    if rung.channel == "none":
        target, changes = Target(), ()
    elif rung_name in ("roll_back", "open_revert_pr"):
        target, changes = candidate.target, _cause_fields(candidate)
    elif rung_name == "quarantine":
        target = candidate.target
        named_pod = target.kind == "Pod" and bool(target.name)
        changes = (FieldChange(POD_SERVING, expected_current="true", desired="false"),) if named_pod else ()
    else:
        target, changes = candidate.target, ()
    reversible = rung.reversible
    if rung_name in ("roll_back", "open_revert_pr") and (not changes or any(c.desired is None for c in changes)):
        reversible = None  # no known previous value: reversibility is unknown, so automatic execution is blocked
    if rung_name == "quarantine" and not changes:
        reversible = None  # no named pod: never quarantine a whole service; automatic execution is blocked
    return Action(
        action_id=f"{incident_id}:p{plan_version}:{rung_name}",
        rung=rung_name,
        target=target,
        changes=changes,
        idempotency_class=rung.idempotency,
        reversible=reversible,
        undo=_undo(changes),
        blast_scope=dict(candidate.blast_scope),
        required_autonomy=rung.autonomy,
        channel=rung.channel,
        evidence_refs=candidate.evidence_refs,
        rationale=f"least invasive rung valid for mechanism {candidate.mechanism}",
    )


def propose(
    incident_id: str,
    plan_id: str,
    version: int,
    candidate: Candidate,
    policy: Policy,
    proposed_by: str,
    forced_rung: str | None = None,
) -> Plan:
    rung, skipped = choose_rung(candidate.mechanism, policy, forced_rung)
    action = build_action(incident_id, version, rung, candidate, policy)
    return Plan(incident_id, plan_id, version, candidate.mechanism, (action,), skipped, proposed_by)
