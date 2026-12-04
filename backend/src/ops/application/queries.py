"""Read views for the API and UI. Reads come from projections and the event log, never from process memory."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ops.domain.errors import DomainError
from ops.domain.ports import TransactionalStore

TRAJECTORY_TYPES = frozenset(
    {
        "agent_step",
        "agent_budget_exceeded",
        "stage_started",
        "stage_completed",
        "stage_stopped",
        "injection_flagged",
        "correction_reused",
        "guard_rejected",
    }
)
_ENTITY_PREFIXES = ("incident:", "run:", "control:")


def _cause_summary(doc: Mapping[str, Any]) -> dict[str, Any] | None:
    """Inbox line: the confirmed cause, else the latest proposal's top candidate, else the decline."""
    att = doc.get("attribution") or {}
    c, certainty = att.get("confirmed"), "confirmed"
    if not c and att.get("proposals"):
        last = att["proposals"][-1]
        c = (last.get("candidates") or [None])[0]
        certainty = "declined (candidate for review)" if last.get("declined") else "proposed"
    if not c:
        return {"certainty": "declined"} if att.get("declined") else None
    return {"certainty": certainty, "change_ref": c.get("change_ref") or (c.get("changes") or [{}])[0].get("commit"),
            "target": c.get("target_label") or "/".join(x for x in ((c.get("target") or {}).get("kind"),
                                                                     (c.get("target") or {}).get("name")) if x),
            "mechanism": c.get("mechanism")}


class Queries:
    def __init__(self, store: TransactionalStore) -> None:
        self.store = store

    def incidents(self, filters: Mapping[str, Any]) -> dict[str, Any]:
        rows = self.store.incidents(filters)
        return {
            "items": [
                {
                    "incident_id": r["incident_id"],
                    "status": r["status"],
                    "severity": r["severity"],
                    "service": r["doc"].get("service"),
                    "decision_time": r["doc"].get("decision_time"),
                    "opened_at": r["doc"].get("opened_at"),
                    "run_id": r["doc"].get("run_id"),
                    "cause": _cause_summary(r["doc"]),
                    "approval_owner": (r["doc"].get("approval_request") or {}).get("approver_role"),
                    "version": r["last_seq"],
                }
                for r in rows
            ],
            "limit": int(filters.get("limit", 100)),
            "offset": int(filters.get("offset", 0)),
        }

    def incident(self, incident_id: str) -> dict[str, Any]:
        row = self.store.incident(incident_id)
        if row is None:
            raise DomainError("NOT_FOUND", f"incident {incident_id!r} not found", "No other incident is substituted.")
        doc = dict(row["doc"])
        doc["history"] = self.store.events(f"incident:{incident_id}")
        return doc

    def history(self, entity_id: str) -> dict[str, Any]:
        stream = entity_id if entity_id.startswith(_ENTITY_PREFIXES) else f"incident:{entity_id}"
        events = self.store.events(stream)
        if not events:
            raise DomainError(
                "NOT_FOUND",
                f"no history for {entity_id!r}",
                "Use an incident id, or a stream id such as run:<id> or control:global.",
            )
        return {"entity_id": entity_id, "stream_id": stream, "events": events}

    def trajectory(self, incident_id: str) -> dict[str, Any]:
        events = self.store.events(f"incident:{incident_id}")
        if not events:
            raise DomainError("NOT_FOUND", f"incident {incident_id!r} not found")
        steps = [e for e in events if e["type"] in TRAJECTORY_TYPES]
        return {"incident_id": incident_id, "steps": steps, "count": len(steps)}

    def run(self, run_id: str) -> dict[str, Any]:
        row = self.store.run(run_id)
        if row is None:
            raise DomainError("NOT_FOUND", f"run {run_id!r} not found")
        row["history"] = self.store.events(f"run:{run_id}")
        return row
