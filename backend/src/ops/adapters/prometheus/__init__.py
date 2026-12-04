"""Prometheus adapter (MetricsQuery port, R9): bounded instant/range PromQL over HTTP.

Bounds: range <= `max_range` (72 h by default, the evaluator horizon), <= 11,000 points per series (Prometheus' own
limit), <= `max_series` series per query; every query is charged to the per-incident budget. A missing sample is
`None` (no data), never zero.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from .._http import LiveBackend

MAX_POINTS = 11_000


class PrometheusQuery:
    name = "prometheus"

    def __init__(self, backend: LiveBackend, *, max_range: timedelta = timedelta(hours=72), max_series: int = 200):
        self.backend, self.max_range, self.max_series = backend, max_range, max_series

    def _bound(self, start: datetime, end: datetime, step_s: int) -> None:
        if end <= start:
            raise ValueError("query range end must be after start")
        if end - start > self.max_range + timedelta(minutes=1):
            raise ValueError(f"query range {end - start} exceeds the bound {self.max_range}")
        if (end - start).total_seconds() / step_s > MAX_POINTS:
            raise ValueError(f"{(end - start).total_seconds() / step_s:.0f} points per series exceeds {MAX_POINTS}")

    def instant(self, selector: str, at: datetime, *, refresh: bool = False) -> Sequence[dict[str, Any]]:
        data = self.backend.get_json(
            "/api/v1/query", {"query": selector, "time": at.timestamp()}, what=f"instant {selector}", refresh=refresh
        )
        return [
            {"labels": dict(r["metric"]), "value": float(r["value"][1]), "query": selector, "at": at.isoformat()}
            for r in data["data"]["result"][: self.max_series]
        ]

    def range(
        self, selector: str, start: datetime, end: datetime, step_s: int, *, raw_samples: bool = False
    ) -> Sequence[dict[str, Any]]:
        """Returns one record per series with `values` aligned to the [start, end] grid (None = no sample).

        With `raw_samples`, the selector is wrapped as `last_over_time(sel[step-1s])`: PromQL's 5-minute lookback
        would otherwise repeat the last value across a scrape gap and turn "no data" into a flat counter."""
        self._bound(start, end, step_s)
        query = f"last_over_time({selector}[{max(step_s - 1, 1)}s])" if raw_samples else selector
        data = self.backend.get_json(
            "/api/v1/query_range",
            {"query": query, "start": start.timestamp(), "end": end.timestamp(), "step": step_s},
            what=f"range {query}",
        )
        base_name = selector.split("{", 1)[0].strip() or None
        result = data["data"]["result"]
        truncated = len(result) > self.max_series
        n = int((end - start).total_seconds() // step_s) + 1
        t0 = start.timestamp()
        out = []
        for r in result[: self.max_series]:
            labels = dict(r["metric"])
            name = labels.pop("__name__", None) or base_name
            values: list[float | None] = [None] * n
            for ts, v in r.get("values", []):
                i = round((float(ts) - t0) / step_s)
                if 0 <= i < n:
                    values[i] = float(v)
            out.append(
                {
                    "name": name,
                    "labels": labels,
                    "values": values,
                    "query": query,
                    "range": (start.isoformat(), end.isoformat()),
                    "step_s": step_s,
                    "truncated": truncated,
                }
            )
        return out
