"""TEST-ONLY: build the facts an attribution would carry from organizer fixture records, so guard and lifecycle tests
run on real fixture data. Which commit is "the cause" is chosen by each test (it is oracle knowledge, plan.md §18);
nothing here is imported by `src/`, and the domain never sees fixture IDs or scenario letters."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ops.adapters.paths import FIXTURES_DIR

_KIND_BY_DIR = {"destinationrules": "DestinationRule", "virtualservices": "VirtualService"}


def compact_doc(name: str) -> dict[str, Any]:
    letter = name.split("/")[-1]
    sub = "corrected/" if name.startswith("corrected/") else ""
    return json.loads((FIXTURES_DIR / f"{sub}scenario-{letter}.compact.json").read_text(encoding="utf-8"))


def advanced_doc(rel: str) -> dict[str, Any]:
    return json.loads((FIXTURES_DIR / "advanced" / rel).read_text(encoding="utf-8"))


def _kind(path: str) -> str | None:
    return _KIND_BY_DIR.get(Path(path).parts[0]) if path else None


def _principal_kind(author: str | None) -> str:
    return "human" if author and "@" in author else "unknown"


def change_from_revision(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "target": {
            "kind": r["object_kind"],
            "name": r["object_name"],
            "repository": r["repository"],
            "path": r["path"],
        },
        "field": r["field"],
        "previous": r["previous_value"],
        "current": r["current_value"],
        "commit": r["commit_sha"],
        "principal": r["author"],
        "principal_kind": _principal_kind(r["author"]),
        "committed_at": r["committed_at"],
        "merged_at": r.get("merged_at"),
        "synced_at": r.get("synced_at"),
        "message": r["message"],
        "change_record": r.get("change_record"),
        "is_emergency": bool(r.get("is_emergency")),
    }


def change_from_git_event(e: dict[str, Any]) -> dict[str, Any]:
    name = Path(e["path"]).stem
    return {
        "target": {"kind": _kind(e["path"]), "name": name, "repository": e["repo"], "path": e["path"]},
        "field": e.get("field"),
        "previous": e.get("previous"),
        "current": e.get("current"),
        "commit": e["sha"],
        "principal": e.get("author"),
        "principal_kind": _principal_kind(e.get("author")),
        "committed_at": e["at"],
        "merged_at": None,
        "synced_at": None,
        "message": e.get("message", ""),
        "change_record": e.get("change_record"),
        "is_emergency": bool(e.get("is_emergency")),
    }


def candidate(
    changes: list[dict[str, Any]],
    *,
    mechanism: str = "config_capacity_limit",
    routes: int | None = 1,
    services: int | None = 1,
    cid: str = "C1",
    ruled_out: tuple[str, ...] = ("older pool change ruled out by timing",),
) -> dict[str, Any]:
    t = changes[0]["target"]
    return {
        "candidate_id": cid,
        "mechanism": mechanism,
        "target": t,
        "changes": changes,
        "evidence_refs": ["E1", "E2", "E3"],
        "ruled_out": list(ruled_out),
        "blast_scope": {"routes": routes, "services": services},
    }


def compact_cause(name: str, commit: str, **kw: Any) -> dict[str, Any]:
    doc = compact_doc(name)
    changes = [change_from_revision(r) for r in doc["config_revisions"] if r["commit_sha"] == commit]
    assert changes, f"commit {commit} not in {name}"
    return candidate(changes, **kw)


def open_command(doc: dict[str, Any], **extra: Any) -> dict[str, Any]:
    ctx = doc["context"]
    return {
        "type": "open_incident",
        "service": "payments-api",
        "severity": "SEV-1",
        "window": doc["window"],
        "decision_time": ctx.get("decision_time") or doc["window"]["end"],
        "context": {k: ctx[k] for k in ("controllers", "sync_windows", "declared_emergency_pattern") if k in ctx},
        **extra,
    }
