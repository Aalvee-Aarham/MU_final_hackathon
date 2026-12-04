"""Demo identity capability matrix (D21, plan.md §7.4). The server checks it; the request body is never trusted for
the actor. `system` is the pipeline/worker identity and never reaches the HTTP API from a browser."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .errors import DomainError

HUMAN_ROLES = ("sre", "platform", "owner", "manager")
ROLES = HUMAN_ROLES + ("agent", "system")

CAPABILITIES: Mapping[str, frozenset[str]] = {
    "read": frozenset(ROLES),
    "open_incident": frozenset({"system"}),
    "propose_attribution": frozenset({"agent", "system"}),
    "review_attribution": frozenset({"sre", "platform", "owner"}),  # owner: own service only
    "propose_plan": frozenset({"sre", "platform", "agent", "system"}),
    "edit_plan": frozenset({"sre", "platform"}),
    "approve_mesh": frozenset({"platform"}),
    "approve_other": frozenset({"sre", "platform"}),
    "execute": frozenset({"sre", "platform", "agent"}),  # agent: L3 allowlist only (checked by the command)
    "record_execution": frozenset({"system"}),
    "record_verification": frozenset({"system"}),
    "record_saga_step": frozenset({"system"}),
    "review_pr": frozenset({"platform"}),  # the exact diff digest of a mesh desired-state change (D15)
    "return_to_planning": frozenset({"sre", "platform"}),
    "escalate": frozenset({"sre", "platform", "system"}),
    "resume": frozenset({"sre", "platform"}),
    "set_autonomy": frozenset({"sre", "platform"}),
    "kill_switch": frozenset({"sre", "platform"}),
    "control_flags": frozenset({"sre", "platform"}),
    "takeover": frozenset({"sre", "platform"}),
    "change_severity": frozenset({"sre", "platform"}),
    "close": frozenset({"sre"}),
    "reopen": frozenset({"sre", "platform"}),
    "observe_change": frozenset({"system", "agent"}),
    "start_run": frozenset({"sre", "platform", "system"}),  # system: an authenticated alert webhook (roadmap #1)
}


@dataclass(frozen=True, slots=True)
class Actor:
    id: str
    role: str
    service: str | None = None  # the owner role's own service

    def __post_init__(self) -> None:
        if self.role not in ROLES:
            raise DomainError("FORBIDDEN_ROLE", f"unknown role {self.role!r}", f"Known roles: {', '.join(ROLES)}.")
        if not self.id:
            raise DomainError("FORBIDDEN_ROLE", "missing actor id", "Send X-Demo-User with X-Demo-Role.")

    @property
    def is_human(self) -> bool:
        return self.role in HUMAN_ROLES


def holders(capability: str) -> str:
    return ", ".join(sorted(CAPABILITIES[capability]))


def require(actor: Actor, capability: str, *, service: str | None = None) -> None:
    allowed = CAPABILITIES[capability]
    if actor.role not in allowed:
        raise DomainError(
            "FORBIDDEN_ROLE",
            f"role {actor.role} cannot {capability.replace('_', ' ')}",
            f"Capability '{capability}' is held by: {holders(capability)}.",
        )
    if actor.role == "owner" and service is not None and actor.service != service:
        raise DomainError(
            "FORBIDDEN_ROLE",
            f"owner of {actor.service or 'no service'} cannot act on {service}",
            f"Capability '{capability}' for {service} is held by: sre, platform, or its owner.",
        )
