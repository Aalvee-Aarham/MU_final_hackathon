"""Fixture datasets -> TelemetryBundle (the same shape a live adapter fills). The adapter may pick input files by
name; that name never reaches the domain (AGENTS.md, plan.md D20).

    corrected/<A-H>      Part I corrected reading (default)        <A-H>   Part I legacy reading
    advanced/<I-Q>       Part II advanced scenario                 variant/<name>   Part II variant
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from ops.application.evidence import TelemetryBundle
from ops.domain.errors import DomainError

from ..paths import FIXTURES_DIR
from . import custom
from .otlp import logs_from_otlp, spans_from_otlp

_PART1 = re.compile(r"^(corrected/)?([A-H])$")
_ADV = re.compile(r"^advanced/([I-Q])$")
_VAR = re.compile(r"^(?:variant|advanced/variants)/([a-z0-9-]+)$")  # both spellings: Stream 2 CLI, Stream 1 API
FIXTURE_SOURCES = {"git": "queried", "gitops": "queried", "k8s_audit": "queried", "feature_flag": "queried"}


def path_for(name: str, root: Path = FIXTURES_DIR) -> Path:
    if custom.is_custom(name):
        p = custom.path(name)
    elif m := _PART1.match(name):
        p = root / (m.group(1) or "") / f"scenario-{m.group(2)}.compact.json"
    elif m := _ADV.match(name):
        p = root / "advanced" / f"scenario-{m.group(1)}.json"
    elif m := _VAR.match(name):
        p = root / "advanced" / "variants" / f"{m.group(1)}.json"
    else:
        p = None
    if p is None or not p.exists():
        raise DomainError(
            "NOT_FOUND",
            f"dataset {name!r} not found",
            "Use corrected/<A-H>, <A-H>, advanced/<I-Q>, variant/<name> or custom/<name>; nothing is substituted.",
        )
    return p


def available() -> list[str]:
    names = [f"corrected/{c}" for c in "ABCDEFGH"] + list("ABCDEFGH") + [f"advanced/{c}" for c in "IJKLMNOPQ"]
    names += sorted(f"variant/{p.stem}" for p in (FIXTURES_DIR / "advanced" / "variants").glob("*.json"))
    names += [s["name"] for s in custom.listing() if s["kind"] != "invalid"]
    return [n for n in names if _exists(n)]


def is_counters(name: str) -> bool:
    """True when the dataset is a Part II (72 h counters) document; custom scenarios are decided by content."""
    if custom.is_custom(name):
        return custom.kind(name) == "part2"
    return name.startswith(("advanced/", "variant/"))


def _exists(name: str) -> bool:
    try:
        path_for(name)
        return True
    except DomainError:
        return False


def load(name: str, root: Path = FIXTURES_DIR) -> TelemetryBundle:
    path = path_for(name, root)
    return bundle_from_doc(json.loads(path.read_text(encoding="utf-8")))


def bundle_from_doc(doc: dict[str, Any]) -> TelemetryBundle:
    if "request_observations" in doc:
        return _part_one(doc)
    return _part_two(doc)


def _part_one(doc: dict[str, Any]) -> TelemetryBundle:
    ctx = dict(doc.get("context") or {})
    start, end = datetime.fromisoformat(doc["window"]["start"]), datetime.fromisoformat(doc["window"]["end"])
    decision = datetime.fromisoformat(ctx["decision_time"]) if ctx.get("decision_time") else end
    logs = []
    for line in doc.get("log_lines", []):
        msg = line.get("message") or ""
        try:
            payload = json.loads(msg)
        except ValueError:
            payload = None
        text = payload.get("msg", msg) if isinstance(payload, dict) else msg
        logs.append(
            {
                "id": line["id"],
                "time": datetime.fromisoformat(line["timestamp"]) if line.get("timestamp") else None,
                "service": line.get("service"),
                "level": str(line.get("level", "")).upper(),
                "text": text,
                "trace_id": line.get("trace_id"),
                "attrs": {k: v for k, v in (payload or {}).items() if k != "msg"} if isinstance(payload, dict) else {},
                "flags": line.get("response_flags"),
                "raw": line,
            }
        )
    spans = []
    for s in doc.get("trace_spans", []):
        a = dict(s.get("attributes") or {})
        status = a.get("http.response.status_code", a.get("http.status_code"))
        spans.append(
            {
                "id": s["id"],
                "trace_id": s.get("trace_id"),
                "span_id": s.get("span_id"),
                "parent_span_id": s.get("parent_span_id"),
                "service": s.get("service"),
                "kind": s.get("span_kind"),
                "status": int(status) if status is not None else None,
                "flags": a.get("response_flags"),
                "peer": a.get("server.address"),
                "upstream_cluster": a.get("upstream_cluster"),
                "duration_ms": None,
                "attrs": a,
                "orphan": s.get("span_kind") == "CLIENT" and not s.get("parent_span_id"),
                "raw": s,
            }
        )
    changes = []
    for c in doc.get("config_revisions", []):
        changes.append(
            {
                "id": c["id"],
                "source": "git",
                "at": c.get("synced_at") or c.get("merged_at") or c.get("committed_at"),
                "repo": c.get("repository"),
                "path": c.get("path"),
                "object": f"{c.get('object_kind')}/{c.get('object_name')}",
                "sha": c.get("commit_sha"),
                "field": c.get("field"),
                "previous": c.get("previous_value"),
                "current": c.get("current_value"),
                "author": c.get("author"),
                "merged_by": c.get("merged_by"),
                "committed_at": c.get("committed_at"),
                "merged_at": c.get("merged_at"),
                "synced_at": c.get("synced_at"),
                "message": c.get("message"),
                "is_emergency": c.get("is_emergency"),
                "change_record": c.get("change_record"),
            }
        )
    return TelemetryBundle(
        window_start=start,
        window_end=end,
        decision_time=decision,
        provenance="fixture",
        adapter="fixture",
        window_metrics=list(doc.get("metric_series", [])),
        spans=spans,
        logs=logs,
        changes=changes,
        context={k: v for k, v in ctx.items() if k not in ("services", "edge_path")},
        directory_context={"services": ctx.get("services", []), "edge_path": ctx.get("edge_path", [])},
        sources_available={
            "git": "queried",
            "gitops": "unavailable: not part of the Part I fixture format",
            "k8s_audit": "unavailable: not part of the Part I fixture format",
            "feature_flag": "unavailable: not part of the Part I fixture format",
        },
    )


def _part_two(doc: dict[str, Any]) -> TelemetryBundle:
    w = doc["window"]
    start, end = datetime.fromisoformat(w["start"]), datetime.fromisoformat(w["end"])
    ctx = dict(doc.get("context") or {})
    decision = datetime.fromisoformat(ctx["decision_time"]) if ctx.get("decision_time") else end
    otlp = doc.get("otlp") or {}
    return TelemetryBundle(
        window_start=start,
        window_end=end,
        decision_time=decision,
        provenance="fixture",
        adapter="fixture",
        step_seconds=int(w.get("step_seconds", 60)),
        series=list(doc.get("counters", [])),
        spans=spans_from_otlp(otlp.get("traces") or {}),
        logs=logs_from_otlp(otlp.get("logs") or {}),
        changes=[dict(c) for c in doc.get("change_events", [])],
        context=ctx,
        directory_context=None,
        sources_available=dict(FIXTURE_SOURCES),
    )
