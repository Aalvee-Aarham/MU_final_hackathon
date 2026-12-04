"""OTLP/JSON Anti-Corruption Layer (R7/R9): one normalised span/log shape for fixture payloads and live backends.

Old and new semantic-convention names are both kept in `attrs` (raw preserved); the canonical field is added:
`http.response.status_code` wins over legacy `http.status_code`; resource `service.name` wins over a log attribute
`Service_Name`. Names are copied exactly - a `-cache` suffix is never stripped.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

KIND = {1: "INTERNAL", 2: "SERVER", 3: "CLIENT", 4: "PRODUCER", 5: "CONSUMER"}
_HEX = set("0123456789abcdefABCDEF")


def _id(value: Any) -> str | None:
    """OTLP/JSON IDs are hex; protobuf-JSON (Tempo) encodes the same bytes as base64. Normalise to lower hex."""
    if not value:
        return None
    v = str(value)
    if len(v) in (16, 32) and set(v) <= _HEX:
        return v.lower()
    try:
        return base64.b64decode(v, validate=True).hex()
    except (binascii.Error, ValueError):
        return v


def _kind(value: Any) -> str:
    if isinstance(value, str) and not value.isdigit():
        return value.replace("SPAN_KIND_", "").upper()
    try:
        return KIND.get(int(value or 0), str(value))
    except (TypeError, ValueError):
        return str(value)


def _status(value: Any) -> int | None:
    if isinstance(value, str) and not value.isdigit():
        return {"STATUS_CODE_UNSET": 0, "STATUS_CODE_OK": 1, "STATUS_CODE_ERROR": 2}.get(value)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _value(v: Mapping[str, Any]) -> Any:
    if "stringValue" in v:
        return v["stringValue"]
    if "intValue" in v:
        return int(v["intValue"])
    if "doubleValue" in v:
        return float(v["doubleValue"])
    if "boolValue" in v:
        return bool(v["boolValue"])
    return next(iter(v.values()), None) if v else None


def attrs(items: list[Mapping[str, Any]] | None) -> dict[str, Any]:
    return {a["key"]: _value(a.get("value") or {}) for a in items or []}


def _ts(nanos: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(nanos) / 1e9, tz=UTC)
    except (TypeError, ValueError):
        return None


def status_code(a: Mapping[str, Any]) -> int | None:
    v = a.get("http.response.status_code", a.get("http.status_code"))
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def spans_from_otlp(doc: Mapping[str, Any]) -> list[dict[str, Any]]:
    out = []
    for rs in doc.get("resourceSpans", []) or []:
        res = attrs((rs.get("resource") or {}).get("attributes"))
        for ss in rs.get("scopeSpans") or rs.get("instrumentationLibrarySpans") or []:
            for sp in ss.get("spans", []) or []:
                a = attrs(sp.get("attributes"))
                start, end = _ts(sp.get("startTimeUnixNano")), _ts(sp.get("endTimeUnixNano"))
                kind = _kind(sp.get("kind"))
                out.append(
                    {
                        "trace_id": _id(sp.get("traceId")),
                        "span_id": _id(sp.get("spanId")),
                        "parent_span_id": _id(sp.get("parentSpanId")),
                        "name": sp.get("name"),
                        "service": res.get("service.name"),
                        "kind": kind,
                        "start": start,
                        "end": end,
                        "duration_ms": (end - start).total_seconds() * 1000 if start and end else None,
                        "status": status_code(a),
                        "otel_status": _status((sp.get("status") or {}).get("code")),
                        "flags": a.get("response_flags"),
                        "peer": a.get("server.address"),
                        "upstream_cluster": a.get("upstream_cluster"),
                        "attrs": a,
                        "resource": res,
                        "orphan": kind == "CLIENT" and not sp.get("parentSpanId"),
                        "raw": sp,
                    }
                )
    return out


def logs_from_otlp(doc: Mapping[str, Any]) -> list[dict[str, Any]]:
    out = []
    for rl in doc.get("resourceLogs", []) or []:
        res = attrs((rl.get("resource") or {}).get("attributes"))
        for sl in rl.get("scopeLogs", []) or []:
            for lr in sl.get("logRecords", []) or []:
                a = attrs(lr.get("attributes"))
                body = lr.get("body") or {}
                text = body.get("stringValue") if isinstance(body, Mapping) else str(body)
                out.append(
                    {
                        "time": _ts(lr.get("timeUnixNano")),
                        "service": res.get("service.name") or a.get("Service_Name"),
                        "level": str(lr.get("severityText") or "").upper(),
                        "text": text or "",
                        "trace_id": lr.get("traceId") or None,
                        "attrs": a,
                        "resource": res,
                        "flags": a.get("response_flags"),
                        "raw": lr,
                    }
                )
    return out
