"""Tempo adapter (TraceQuery port, R9): bounded TraceQL search plus trace lookup by ID, normalised by the OTLP ACL.

Tempo returns protobuf-JSON: IDs may be base64 and enums may be names (`SPAN_KIND_CLIENT`); the ACL accepts both and
emits the same span shape as the fixture path.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from .._http import LiveBackend
from ..fixture.otlp import spans_from_otlp


class TempoQuery:
    name = "tempo"

    def __init__(self, backend: LiveBackend, *, max_traces: int = 50, max_range_s: float = 72 * 3600):
        self.backend, self.max_traces, self.max_range_s = backend, max_traces, max_range_s

    def search(
        self, query: str, start: datetime, end: datetime, limit: int, *, refresh: bool = False
    ) -> Sequence[dict[str, Any]]:
        if (end - start).total_seconds() > self.max_range_s:
            raise ValueError(f"trace query range exceeds {self.max_range_s / 3600:.0f} h")
        data = self.backend.get_json(
            "/api/search",
            {
                "q": query,
                "start": int(start.timestamp()),
                "end": int(end.timestamp()) + 1,
                "limit": min(int(limit), self.max_traces),
                "spss": 100,
            },
            what=f"traceql {query}",
            refresh=refresh,
        )
        return [
            {
                "trace_id": t.get("traceID"),
                "root_service": t.get("rootServiceName"),
                "root_name": t.get("rootTraceName"),
                "start_ns": t.get("startTimeUnixNano"),
                "duration_ms": t.get("durationMs"),
                "query": query,
                "raw": t,
            }
            for t in data.get("traces") or []
        ]

    def get(self, trace_id: str, *, refresh: bool = False) -> Sequence[dict[str, Any]]:
        data = self.backend.get_json(f"/api/traces/{trace_id}", None, what=f"trace {trace_id}", refresh=refresh)
        batches = data.get("batches") or data.get("resourceSpans") or (data.get("trace") or {}).get("resourceSpans")
        return spans_from_otlp({"resourceSpans": batches or []})
