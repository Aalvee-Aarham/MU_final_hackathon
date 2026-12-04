"""Typed remediation actions and plans with a content digest (R4, plan.md §8.6, §5.3 Command).

An approval binds the exact digest. Any edit produces a new plan version with a new digest, so an older approval
can never authorise changed arguments.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from typing import Any


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class Target:
    kind: str | None = None
    name: str | None = None
    repository: str | None = None
    path: str | None = None

    @property
    def object_key(self) -> tuple[str | None, str | None]:
        return self.kind, self.name

    @property
    def location(self) -> str | None:
        """repository/path, the string controller ownership is matched against."""
        if self.repository is None:
            return None
        return f"{self.repository}/{self.path}" if self.path else self.repository


@dataclass(frozen=True, slots=True)
class FieldChange:
    path: str
    expected_current: str | None  # compare-and-set precondition the worker re-checks before the effect
    desired: str | None


@dataclass(frozen=True, slots=True)
class Action:
    action_id: str
    rung: str
    target: Target
    changes: tuple[FieldChange, ...]
    idempotency_class: str
    reversible: bool | None  # None = unknown: blocks automatic execution
    undo: tuple[FieldChange, ...]
    blast_scope: Mapping[str, int | None]  # {"routes": n, "services": n}; None = unknown
    required_autonomy: str
    channel: str
    evidence_refs: tuple[str, ...]
    rationale: str = ""

    def content(self) -> dict[str, Any]:
        """Everything an approval covers. Excludes nothing that changes the effect."""
        d = asdict(self)
        d["blast_scope"] = dict(self.blast_scope)
        return d

    @property
    def digest(self) -> str:
        return sha256(self.content())


@dataclass(frozen=True, slots=True)
class Skipped:
    rung: str
    reason: str


@dataclass(frozen=True, slots=True)
class Plan:
    incident_id: str
    plan_id: str
    version: int
    mechanism: str
    actions: tuple[Action, ...]
    skipped: tuple[Skipped, ...] = field(default=())
    proposed_by: str = ""

    @property
    def digest(self) -> str:
        # The incident id is inside the digest so an approval can never be replayed onto another incident.
        return sha256(
            {
                "incident_id": self.incident_id,
                "mechanism": self.mechanism,
                "actions": [a.content() for a in self.actions],
            }
        )

    def action(self, action_id: str) -> Action | None:
        return next((a for a in self.actions if a.action_id == action_id), None)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["digest"] = self.digest
        for a, src in zip(d["actions"], self.actions, strict=True):
            a["blast_scope"] = dict(src.blast_scope)
            a["digest"] = src.digest
        return d

    def edited(self, new_plan_id: str, edits: Sequence[Mapping[str, Any]], actor: str) -> Plan:
        """Apply human edits ({action_id, changes?: [{path, desired}], blast_scope?}) and return the next version.
        Only desired values and blast scope are editable; the target and rung come from the attributed cause."""
        by_id = {a.action_id: a for a in self.actions}
        actions = list(self.actions)
        for e in edits:
            a = by_id.get(str(e.get("action_id")))
            if a is None:
                raise KeyError(e.get("action_id"))
            changes = a.changes
            if "changes" in e:
                desired = {c["path"]: c.get("desired") for c in e["changes"]}
                unknown = set(desired) - {c.path for c in a.changes}
                if unknown:
                    raise KeyError(f"fields not in action {a.action_id}: {sorted(unknown)}")
                changes = tuple(
                    replace(c, desired=str(desired[c.path]) if c.path in desired else c.desired) for c in a.changes
                )
            blast = dict(e["blast_scope"]) if "blast_scope" in e else a.blast_scope
            new = replace(a, changes=changes, blast_scope=blast)
            actions[actions.index(a)] = new
            by_id[a.action_id] = new
        return replace(self, plan_id=new_plan_id, version=self.version + 1, actions=tuple(actions), proposed_by=actor)


def action_from_dict(d: Mapping[str, Any]) -> Action:
    return Action(
        action_id=d["action_id"],
        rung=d["rung"],
        target=Target(**d["target"]),
        changes=tuple(FieldChange(**c) for c in d["changes"]),
        idempotency_class=d["idempotency_class"],
        reversible=d["reversible"],
        undo=tuple(FieldChange(**c) for c in d["undo"]),
        blast_scope=dict(d["blast_scope"]),
        required_autonomy=d["required_autonomy"],
        channel=d["channel"],
        evidence_refs=tuple(d["evidence_refs"]),
        rationale=d.get("rationale", ""),
    )


def plan_from_dict(d: Mapping[str, Any]) -> Plan:
    return Plan(
        incident_id=d["incident_id"],
        plan_id=d["plan_id"],
        version=int(d["version"]),
        mechanism=d["mechanism"],
        actions=tuple(action_from_dict(a) for a in d["actions"]),
        skipped=tuple(Skipped(**s) for s in d.get("skipped", ())),
        proposed_by=d.get("proposed_by", ""),
    )
