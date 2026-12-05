"""Anti-Corruption Layer for fixture evidence (docs/architecture/contracts.md, D22 run-scoped IDs).

Part I compact files carry `metric_series`, `log_lines`, `trace_spans` and `config_revisions` with their original
record IDs. Each becomes an EvidenceRecord whose raw payload is kept untouched. Free text
(log messages, commit messages) is marked untrusted so the input guard scans it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from ops.domain.evidence import EvidenceRecord, RunScope, scoped_id

from .compact import Dataset


def _labels(labels: Mapping[str, Any]) -> str:
    return "{" + ",".join(f'{k}="{v}"' for k, v in labels.items()) + "}"


def _status(attrs: Mapping[str, Any]) -> Any:
    # ACL: stable `http.response.status_code` wins; legacy `http.status_code` is kept in raw and used as fallback
    return attrs.get("http.response.status_code", attrs.get("http.status_code"))


def partone_records(ds: Dataset, run_id: str) -> list[EvidenceRecord]:
    doc = ds.doc
    rng = (ds.window_start.isoformat(), ds.window_end.isoformat())
    out: list[EvidenceRecord] = []
    for m in doc.get("metric_series", []):
        norm = {
            "name": m["name"],
            "labels": dict(m.get("labels") or {}),
            "value": m.get("value"),
            "window_start": m.get("window_start"),
            "window_end": m.get("window_end"),
            "kind": "window_total",
        }
        out.append(
            EvidenceRecord(
                id=scoped_id(run_id, "fixture", m["id"]),
                source_id=m["id"],
                signal="metric",
                adapter="fixture",
                query=f"{m['name']}{_labels(m.get('labels') or {})} over [{m.get('window_start')}, {m.get('window_end')}]",
                range=(m.get("window_start"), m.get("window_end")),
                summary=f"{m['name']}{_labels(m.get('labels') or {})} = {m.get('value')} in the 5-minute window",
                normalized=norm,
                raw=m,
                provenance="fixture",
            )
        )
    for line in doc.get("log_lines", []):
        msg = line.get("message") or ""
        try:
            payload = json.loads(msg)
            text = payload.get("msg", msg) if isinstance(payload, dict) else msg
        except ValueError:
            payload, text = None, msg
        norm = {
            "service": line.get("service"),
            "level": line.get("level"),
            "message": text,
            "trace_id": line.get("trace_id"),
            "request_id": line.get("request_id"),
            "response_flags": line.get("response_flags"),
            "reporter": line.get("reporter"),
            "upstream_cluster": line.get("upstream_cluster"),
            "timestamp": line.get("timestamp"),
            "fields": payload if isinstance(payload, dict) else {},
        }
        flags = f" flags={line.get('response_flags')}" if line.get("response_flags") not in (None, "-") else ""
        out.append(
            EvidenceRecord(
                id=scoped_id(run_id, "fixture", line["id"]),
                source_id=line["id"],
                signal="log",
                adapter="fixture",
                query=f'fixture log_lines service="{line.get("service")}" id={line["id"]}',
                range=rng,
                summary=f"{line.get('service')} {str(line.get('level', '')).upper()}{flags}: {text[:160]}",
                normalized=norm,
                raw=line,
                provenance="fixture",
                untrusted_text=msg,
            )
        )
    for s in doc.get("trace_spans", []):
        attrs = dict(s.get("attributes") or {})
        norm = {
            "service": s.get("service"),
            "kind": s.get("span_kind"),
            "status": s.get("status_code"),
            "trace_id": s.get("trace_id"),
            "span_id": s.get("span_id"),
            "parent_span_id": s.get("parent_span_id"),
            "http_status": _status(attrs),
            "response_flags": attrs.get("response_flags"),
            "peer": attrs.get("server.address"),
            "attributes": attrs,
            "orphan": s.get("span_kind") == "CLIENT" and not s.get("parent_span_id"),
        }
        peer = f" -> {attrs.get('server.address')}" if attrs.get("server.address") else ""
        flags = f" flags={attrs['response_flags']}" if attrs.get("response_flags") else ""
        out.append(
            EvidenceRecord(
                id=scoped_id(run_id, "fixture", s["id"]),
                source_id=s["id"],
                signal="trace",
                adapter="fixture",
                query=f"fixture trace_spans trace_id={s.get('trace_id')}",
                range=rng,
                summary=f"{s.get('span_kind')} span {s.get('service')}{peer} status={_status(attrs)}{flags}",
                normalized=norm,
                raw=s,
                provenance="fixture",
                untrusted_text=json.dumps(attrs) if attrs else None,
            )
        )
    for c in doc.get("config_revisions", []):
        obj = f"{c.get('object_kind')}/{c.get('object_name')}"
        norm = {
            "source": "git",
            "object": obj,
            "repo": c.get("repository"),
            "path": c.get("path"),
            "field": c.get("field"),
            "previous": c.get("previous_value"),
            "current": c.get("current_value"),
            "sha": c.get("commit_sha"),
            "author": c.get("author"),
            "merged_by": c.get("merged_by"),
            "committed_at": c.get("committed_at"),
            "merged_at": c.get("merged_at"),
            "synced_at": c.get("synced_at"),
            "is_emergency": c.get("is_emergency"),
            "change_record": c.get("change_record"),
            "message": c.get("message"),
        }
        out.append(
            EvidenceRecord(
                id=scoped_id(run_id, "fixture", c["id"]),
                source_id=c["id"],
                signal="change",
                adapter="fixture",
                query=f"fixture config_revisions path={c.get('path')} id={c['id']}",
                range=None,
                summary=(
                    f"{obj} {c.get('field')} {c.get('previous_value')}->{c.get('current_value')} commit "
                    f"{c.get('commit_sha')} by {c.get('author')} at {c.get('committed_at')}"
                ),
                normalized=norm,
                raw=c,
                provenance="fixture",
                untrusted_text=c.get("message"),
            )
        )
    return out


def partone_targets(ds: Dataset) -> frozenset[str]:
    objs = {f"{c.get('object_kind')}/{c.get('object_name')}" for c in ds.doc.get("config_revisions", [])}
    return frozenset(o for o in objs if not o.startswith("None/"))


def partone_scope(ds: Dataset, run_id: str, incident_id: str | None = None) -> RunScope:
    scope = RunScope(
        run_id=run_id,
        incident_id=incident_id,
        targets=partone_targets(ds),
        window=(ds.window_start.isoformat(), ds.window_end.isoformat()),
    )
    scope.evidence.extend(partone_records(ds, run_id))
    return scope
