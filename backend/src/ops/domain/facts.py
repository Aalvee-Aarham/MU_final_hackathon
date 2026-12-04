"""Typed facts the safety chain and the planner read: changes, controllers, sync windows, the attributed cause.

They are built from the incident's recorded events (context at detection, the confirmed attribution, later
observed changes). Nothing here knows scenario letters, fixture files or record IDs (AGENTS.md, D20).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from .plan import Target

PRINCIPAL_KINDS = ("human", "bot", "service_account", "unknown")


def parse_time(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value))
    if dt.tzinfo is None:
        raise ValueError(f"timestamp without a UTC offset: {value!r}")
    return dt


def require_time(value: Any, what: str) -> datetime:
    dt = parse_time(value)
    if dt is None:
        raise ValueError(f"{what} is required")
    return dt


@dataclass(frozen=True, slots=True)
class ChangeFact:
    target: Target
    field: str | None
    previous: str | None
    current: str | None
    commit: str | None
    principal: str | None
    principal_kind: str  # human | bot | service_account | unknown
    committed_at: datetime | None
    merged_at: datetime | None
    synced_at: datetime | None
    message: str
    change_record: str | None
    is_emergency: bool
    source: str = "git"

    @classmethod
    def from_mapping(cls, d: Mapping[str, Any]) -> ChangeFact:
        kind = str(d.get("principal_kind") or "unknown")
        if kind not in PRINCIPAL_KINDS:
            raise ValueError(f"principal_kind must be one of {PRINCIPAL_KINDS}")
        t = d.get("target") or {}
        return cls(
            target=Target(t.get("kind"), t.get("name"), t.get("repository"), t.get("path")),
            field=d.get("field"),
            previous=_s(d.get("previous")),
            current=_s(d.get("current")),
            commit=d.get("commit"),
            principal=d.get("principal"),
            principal_kind=kind,
            committed_at=parse_time(d.get("committed_at")),
            merged_at=parse_time(d.get("merged_at")),
            synced_at=parse_time(d.get("synced_at")),
            message=str(d.get("message") or ""),
            change_record=d.get("change_record"),
            is_emergency=bool(d.get("is_emergency", False)),
            source=str(d.get("source") or "git"),
        )


def _s(v: Any) -> str | None:
    return None if v is None else str(v)


@dataclass(frozen=True, slots=True)
class Controller:
    name: str
    app: str | None
    path: str
    self_heal: bool

    @classmethod
    def from_mapping(cls, d: Mapping[str, Any]) -> Controller:
        return cls(str(d["name"]), d.get("app"), str(d["path"]).strip("/"), bool(d.get("self_heal", False)))

    def owns(self, target: Target) -> bool:
        """Exact path ownership: the controller path equals the target location or is a whole-segment prefix."""
        loc = (target.location or "").strip("/")
        return bool(loc) and (loc == self.path or loc.startswith(self.path + "/"))


_DAILY_CRON = re.compile(r"^(\d{1,2}) (\d{1,2}) \* \* \*$")
_DURATION = re.compile(r"^(\d+)([mh])$")


@dataclass(frozen=True, slots=True)
class SyncWindow:
    controller: str | None
    kind: str  # deny | allow
    applications: tuple[str, ...]
    schedule: str | None
    duration: str | None
    timezone: str
    start: datetime | None = None  # explicit one-off window, if given instead of a schedule
    end: datetime | None = None

    @classmethod
    def from_mapping(cls, d: Mapping[str, Any]) -> SyncWindow:
        return cls(
            d.get("controller"),
            str(d.get("kind", "deny")),
            tuple(d.get("applications") or ()),
            d.get("schedule"),
            d.get("duration"),
            str(d.get("timezone") or "UTC"),
            parse_time(d.get("start")),
            parse_time(d.get("end")),
        )

    def applies_to(self, controller: Controller) -> bool:
        if self.controller and self.controller != controller.name:
            return False
        return not self.applications or (controller.app in self.applications)

    def active_interval(self, now: datetime) -> tuple[datetime, datetime] | None:
        """The window interval containing `now`, or None. Raises ValueError when the schedule cannot be evaluated,
        so the caller can hold conservatively instead of guessing."""
        if self.start and self.end:
            return (self.start, self.end) if self.start <= now < self.end else None
        m, d = _DAILY_CRON.match(self.schedule or ""), _DURATION.match(self.duration or "")
        if not m or not d:
            raise ValueError(f"unsupported sync window schedule {self.schedule!r}/{self.duration!r}")
        tz = ZoneInfo(self.timezone)
        minute, hour = int(m.group(1)), int(m.group(2))
        length = timedelta(hours=int(d.group(1))) if d.group(2) == "h" else timedelta(minutes=int(d.group(1)))
        local = now.astimezone(tz)
        for day in (local.date() - timedelta(days=1), local.date()):
            start = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)
            if start <= local < start + length:
                return start, start + length
        return None


@dataclass(frozen=True, slots=True)
class Candidate:
    candidate_id: str
    mechanism: str
    target: Target
    changes: tuple[ChangeFact, ...]
    evidence_refs: tuple[str, ...]
    ruled_out: tuple[str, ...]
    blast_scope: Mapping[str, int | None]

    @classmethod
    def from_mapping(cls, d: Mapping[str, Any]) -> Candidate:
        t = d.get("target") or {}
        blast = d.get("blast_scope") or {}
        return cls(
            candidate_id=str(d["candidate_id"]),
            mechanism=str(d.get("mechanism") or "unknown"),
            target=Target(t.get("kind"), t.get("name"), t.get("repository"), t.get("path")),
            changes=tuple(ChangeFact.from_mapping(c) for c in d.get("changes") or ()),
            evidence_refs=tuple(str(e) for e in d.get("evidence_refs") or ()),
            ruled_out=tuple(str(r) for r in d.get("ruled_out") or ()),
            blast_scope={"routes": blast.get("routes"), "services": blast.get("services")},
        )


def controllers(context: Mapping[str, Any]) -> tuple[Controller, ...]:
    return tuple(Controller.from_mapping(c) for c in context.get("controllers") or ())


def sync_windows(context: Mapping[str, Any]) -> tuple[SyncWindow, ...]:
    return tuple(SyncWindow.from_mapping(w) for w in context.get("sync_windows") or ())


def target_changes(candidate: Candidate | None, observed: Sequence[Mapping[str, Any]]) -> tuple[ChangeFact, ...]:
    """Every known change to the candidate's target object: the cause changes plus any observed later."""
    if candidate is None:
        return ()
    extra = tuple(ChangeFact.from_mapping(c) for c in observed)
    return tuple(c for c in candidate.changes + extra if c.target.object_key == candidate.target.object_key)
