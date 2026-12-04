"""Evidence drawer re-run (R9, plan.md §11.2): re-issue an evidence record's stored query against the live backend and
return the live result next to the stored snapshot. Read-only; charged to the same query budget. Every re-run
query passes `refresh=True`: a live refresh must bypass the run's exact-query cache, never echo the stored copy.

Replay shift (D6): counters were backfilled at their original time (offset 0); logs and traces were replayed shifted
by `offset_ns`, so their stored (decision-clock) range is shifted before the query and shifted back in the answer.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from .live import LiveTelemetry


def _offset(spec: dict[str, Any], offset_ns: int) -> timedelta:
    return timedelta(microseconds=offset_ns // 1000) if spec.get("backend") in ("loki", "tempo") else timedelta(0)


def rerun(record: dict[str, Any], live: LiveTelemetry, offset_ns: int) -> dict[str, Any]:
    spec = dict((record.get("normalized") or {}).get("rerun") or {})
    out: dict[str, Any] = {
        "alias": record.get("alias"),
        "signal": record.get("signal"),
        "backend": spec.get("backend"),
        "query": spec.get("query"),
        "snapshot": record.get("summary"),
    }
    if not spec.get("backend"):
        return {**out, "ok": False, "match": None, "note": spec.get("reason") or "no re-runnable query"}
    off = _offset(spec, offset_ns)
    try:
        if spec["backend"] == "prometheus":
            at = datetime.fromisoformat(spec["time"])
            rows = live.prom.instant(spec["query"], at, refresh=True)
            value = rows[0]["value"] if rows else None
            expect = spec.get("expect")
            match = (
                None
                if value is None or expect is None
                else abs(value - float(expect)) <= max(1.0, 0.01 * abs(float(expect)))
            )
            return {
                **out,
                "ok": True,
                "live_result": value,
                "expected": expect,
                "match": match,
                "note": "PromQL increase() extrapolates to the range edges; equal within 1% or 1 event",
            }
        if spec["backend"] == "loki":
            query = spec["query"]
            tid = spec.get("trace_id")
            if tid:  # stored with the decision-time ID; the backend holds the replay's remapped ID
                query = query.replace(tid, live.replay_trace_id(tid))
            out["query_issued"] = query
            lines = live.loki.search(
                query,
                datetime.fromisoformat(spec["start"]) + off,
                datetime.fromisoformat(spec["end"]) + off,
                int(spec.get("limit", 50)),
                refresh=True,
            )
            texts = [r["text"] for r in lines]
            return {
                **out,
                "ok": True,
                "live_result": texts[:5],
                "match": spec.get("expect_text") in texts,
                "shifted_by_minutes": int(off.total_seconds() // 60),
            }
        if spec["backend"] == "tempo":
            # Tempo serves not-yet-flushed traces from its ingesters only to searches whose range reaches "now"
            end = max(datetime.fromisoformat(spec["end"]) + off, datetime.now(UTC))
            found = live.tempo.search(spec["query"], datetime.fromisoformat(spec["start"]) + off, end, 50, refresh=True)
            backend_tid = live.replay_trace_id(str(spec["trace_id"]))
            ids = [str(t["trace_id"]).lower().lstrip("0") for t in found]
            in_search = backend_tid.lower().lstrip("0") in ids
            spans = live.tempo.get(backend_tid, refresh=True) if in_search else []
            span_found = any(sp.get("span_id") == live.replay_span_id(spec.get("span_id")) for sp in spans)
            return {
                **out,
                "ok": True,
                "live_result": {"traces_matched": len(found), "trace_in_results": in_search, "span_found": span_found},
                "match": in_search and span_found,
                "shifted_by_minutes": int(off.total_seconds() // 60),
            }
    except Exception as exc:  # noqa: BLE001 - a failed re-run is reported, never hidden
        return {**out, "ok": False, "match": None, "note": f"{type(exc).__name__}: {str(exc)[:200]}"}
    return {**out, "ok": False, "match": None, "note": f"unknown backend {spec['backend']!r}"}
