"""Typed safety policy (config/policy.yaml, plan.md §8.6, D24). Built from a plain mapping; the YAML file is read by
an adapter. Every threshold the guards and the planner use lives here, never as a code constant."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

LEVELS = ("L0", "L1", "L2", "L3")
GUARD_NAMES = (
    "shadow_mode",
    "human_recency",
    "emergency",
    "self_heal_ownership",
    "sync_window",
    "idempotency",
    "blast_radius",
    "autonomy",
    "approval",
)
IDEMPOTENCY_CLASSES = ("idempotent", "non_idempotent", "irreversible")
CHANNELS = ("out_of_band", "git", "none")


def level_rank(level: str) -> int:
    if level not in LEVELS:
        raise ValueError(f"unknown autonomy level {level!r}")
    return LEVELS.index(level)


@dataclass(frozen=True, slots=True)
class Rung:
    name: str
    idempotency: str
    reversible: bool | None
    autonomy: str
    channel: str
    scope: str | None = None


@dataclass(frozen=True, slots=True)
class Mechanism:
    name: str
    valid: tuple[str, ...]
    skip: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class Policy:
    guards: tuple[str, ...]
    recency_minutes: int
    recency_inclusive: bool
    unknown_principal_holds: bool
    emergency_pattern: str
    auto_cap_routes: int
    hard_cap_services: int
    ladder: tuple[Rung, ...]
    mechanisms: Mapping[str, Mechanism]
    mesh_kinds: frozenset[str]
    default_autonomy: str
    max_operator_autonomy: str
    max_actions_per_hour: int
    approval_timeout_minutes: int
    approval_valid_minutes: int
    mesh_approver_role: str
    max_replans: int

    def rung(self, name: str) -> Rung:
        for r in self.ladder:
            if r.name == name:
                return r
        raise KeyError(name)

    @classmethod
    def from_mapping(cls, d: Mapping[str, Any]) -> Policy:
        guards = tuple(d["guards"])
        if sorted(guards) != sorted(GUARD_NAMES):
            raise ValueError(f"policy.guards must name each of {GUARD_NAMES} exactly once")
        ladder = []
        for name, r in d["ladder"].items():
            rung = Rung(name, r["idempotency"], r.get("reversible"), r["autonomy"], r["channel"], r.get("scope"))
            if rung.idempotency not in IDEMPOTENCY_CLASSES or rung.channel not in CHANNELS:
                raise ValueError(f"ladder.{name}: bad idempotency or channel")
            level_rank(rung.autonomy)
            ladder.append(rung)
        names = {r.name for r in ladder}
        mechanisms = {}
        for name, m in d["mechanisms"].items():
            valid = tuple(m["valid"])
            unknown = set(valid) - names
            if unknown or not valid:
                raise ValueError(f"mechanisms.{name}: valid rungs must be non-empty ladder names (bad: {unknown})")
            mechanisms[name] = Mechanism(name, valid, dict(m.get("skip") or {}))
        if "unknown" not in mechanisms:
            raise ValueError("mechanisms.unknown is required (the conservative fallback)")
        rec, auto, appr = d["human_recency"], d["autonomy"], d["approvals"]
        policy = cls(
            guards=guards,
            recency_minutes=int(rec["minutes"]),
            recency_inclusive=bool(rec["inclusive"]),
            unknown_principal_holds=rec.get("unknown_principal", "hold") == "hold",
            emergency_pattern=str(d["emergency"]["pattern"]),
            auto_cap_routes=int(d["blast_radius"]["auto_cap_routes"]),
            hard_cap_services=int(d["blast_radius"]["hard_cap_services"]),
            ladder=tuple(ladder),
            mechanisms=mechanisms,
            mesh_kinds=frozenset(d.get("mesh_kinds", ())),
            default_autonomy=auto["default"],
            max_operator_autonomy=auto["max_operator_settable"],
            max_actions_per_hour=int(d["budgets"]["max_actions_per_hour"]),
            approval_timeout_minutes=int(appr["timeout_minutes"]),
            approval_valid_minutes=int(appr.get("valid_minutes", 60)),
            mesh_approver_role=str(appr["mesh_approver_role"]),
            max_replans=int(d["verification"]["max_replans"]),
        )
        level_rank(policy.default_autonomy)
        level_rank(policy.max_operator_autonomy)
        return policy
