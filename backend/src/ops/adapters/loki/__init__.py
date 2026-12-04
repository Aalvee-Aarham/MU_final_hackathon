"""Loki adapter (LogQuery port, R9): bounded LogQL `query_range`, normalised by the same ACL as fixture logs.

Loki stores OTLP attributes as structured metadata with sanitised names (`db.system` -> `db_system`); both spellings are
kept and the canonical dotted one is added. `service.name` (index label `service_name`) wins over a log attribute
`Service_Name`; neither is ever rewritten (`fx-rates-cache` stays `fx-rates-cache`).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from .._http import LiveBackend

_INDEX = {
    "service_name",
    "service_namespace",
    "deployment_environment",
    "detected_level",
    "severity_text",
    "observed_timestamp",
    "trace_id",
    "span_id",
    "flags",
    "severity_number",
    "cha_bagan_replay_id",
    "scope_name",
}
_CANONICAL = {
    "db_system": "db.system",
    "peer_service": "peer.service",
    "http_response_status_code": "http.response.status_code",
    "http_status_code": "http.status_code",
    "server_address": "server.address",
}


def normalise_stream(
    stream: dict[str, Any], ts_ns: str, line: str, meta: dict[str, Any] | None = None
) -> dict[str, Any]:
    labels = {**stream, **(meta or {})}
    svc = labels.get("service_name")
    if not svc or svc == "unknown_service":
        svc = labels.get("Service_Name")
    attrs = {k: v for k, v in labels.items() if k not in _INDEX}
    for k, canon in _CANONICAL.items():
        if k in attrs and canon not in attrs:
            attrs[canon] = attrs[k]
    return {
        "time": datetime.fromtimestamp(int(ts_ns) / 1e9, tz=UTC),
        "service": svc,
        "level": str(labels.get("severity_text") or labels.get("detected_level") or "").upper(),
        "text": line,
        "trace_id": labels.get("trace_id") or None,
        "attrs": attrs,
        "resource": {"service.name": svc},
        "flags": attrs.get("response_flags"),
        "raw": {"stream": stream, "ts": ts_ns, "line": line, "meta": meta},
    }


class LokiQuery:
    name = "loki"

    def __init__(self, backend: LiveBackend, *, max_limit: int = 500, max_range_s: float = 72 * 3600):
        self.backend, self.max_limit, self.max_range_s = backend, max_limit, max_range_s

    def search(
        self, selector: str, start: datetime, end: datetime, limit: int, *, refresh: bool = False
    ) -> Sequence[dict[str, Any]]:
        if (end - start).total_seconds() > self.max_range_s:
            raise ValueError(f"log query range exceeds {self.max_range_s / 3600:.0f} h")
        limit = min(int(limit), self.max_limit)
        data = self.backend.get_json(
            "/loki/api/v1/query_range",
            {
                "query": selector,
                "start": str(int(start.timestamp() * 1e9)),
                "end": str(int(end.timestamp() * 1e9)),
                "limit": limit,
                "direction": "forward",
            },
            what=f"logql {selector}",
            refresh=refresh,
        )
        out = []
        for res in data.get("data", {}).get("result", []):
            stream = dict(res.get("stream") or {})
            for v in res.get("values", []):
                meta = v[2] if len(v) > 2 and isinstance(v[2], dict) else None
                if meta and isinstance(meta.get("structuredMetadata"), dict):
                    meta = meta["structuredMetadata"]
                out.append(normalise_stream(stream, v[0], v[1], meta))
        out.sort(key=lambda r: int(r["raw"]["ts"]))  # ns order; datetime keeps only microseconds
        return out[:limit]
