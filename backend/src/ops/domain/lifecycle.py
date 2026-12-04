"""Incident lifecycle (statement §9, plan.md §8.7). Invalid transitions are impossible: check() raises."""

from __future__ import annotations

from enum import StrEnum

from .errors import DomainError


class Status(StrEnum):
    DETECTED = "DETECTED"
    ATTRIBUTING = "ATTRIBUTING"
    ATTRIBUTED = "ATTRIBUTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    PLANNING = "PLANNING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    RESOLVED = "RESOLVED"
    ESCALATED = "ESCALATED"


S = Status
TRANSITIONS: dict[Status, frozenset[Status]] = {
    S.DETECTED: frozenset({S.ATTRIBUTING}),
    S.ATTRIBUTING: frozenset({S.ATTRIBUTED, S.NEEDS_REVIEW}),
    S.NEEDS_REVIEW: frozenset({S.ATTRIBUTING}),
    S.ATTRIBUTED: frozenset({S.PLANNING}),
    S.PLANNING: frozenset({S.AWAITING_APPROVAL, S.EXECUTING, S.ESCALATED}),
    S.AWAITING_APPROVAL: frozenset({S.EXECUTING, S.NEEDS_REVIEW, S.ESCALATED}),
    S.EXECUTING: frozenset({S.VERIFYING, S.ESCALATED}),
    S.VERIFYING: frozenset({S.RESOLVED, S.PLANNING, S.ESCALATED}),
    S.ESCALATED: frozenset({S.PLANNING}),
    S.RESOLVED: frozenset({S.ATTRIBUTING}),  # reopen; original closure is preserved in history
}


def check(current: Status, target: Status, *, has_verification: bool = False, has_closure: bool = False) -> None:
    """Raise DomainError unless current -> target is legal. RESOLVED needs a verification and a human closure record."""
    if target not in TRANSITIONS[current]:
        allowed = ", ".join(sorted(TRANSITIONS[current]))
        raise DomainError(
            "INVALID_TRANSITION",
            f"{current} -> {target} is not allowed",
            f"Incident stays {current}. Allowed next states: {allowed}.",
        )
    if target is S.RESOLVED and not (has_verification and has_closure):
        raise DomainError(
            "VERIFICATION_REQUIRED",
            "Closure needs a recorded verification and a human closure record",
            f"Incident stays {current}. Record a verified recovery first.",
        )
