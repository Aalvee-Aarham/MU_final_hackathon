"""Live telemetry bundle (R7/R9): the same `TelemetryBundle` the fixture adapter fills, but every metric, log and span
comes from Prometheus, Loki and Tempo through bounded, budgeted queries. Dataset metadata that is not telemetry
(window, declared context, change events) still comes from the dataset file via the `changes` fixture adapter.

Counters were backfilled with their original timestamps (offset 0); traces and logs were replayed shifted by
`offset_ns` (runtime/telemetry/loaded.json), so their queries run on the shifted window and every timestamp is shifted
back before analysis: the decision clock never sees replay time.

Degradation (plan.md §11.1): metrics are required (no metrics, no analysis: `LiveUnavailable`); a Loki or Tempo outage,
or a spent query budget, becomes a labelled gap plus an `adapter_degraded` record and the analysis continues on what
was fetched. Nothing is filled in.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from ops.application.evidence import TelemetryBundle

from .._http import LiveBackend
from .._resilience import CircuitOpen, PermanentError, QueryBudget, QueryBudgetExceeded
from ..fixture import datasets
from ..loki import LokiQuery
from ..prometheus import PrometheusQuery
from ..tempo import TempoQuery
from . import replay

METRICS = (
    "istio_requests_total",
    "envoy_cluster_upstream_cx_overflow",
    "envoy_cluster_upstream_rq_pending_overflow",
    "envoy_cluster_upstream_rq_active_overflow",
    "envoy_cluster_outlier_detection_ejections_active",
    'istio_request_duration_milliseconds_bucket{le="300"}',
    "istio_request_duration_milliseconds_count",
)
GAUGES = {"envoy_cluster_outlier_detection_ejections_active"}
LOG_SELECTOR = '{service_name=~".+"}'
_BACKEND_ERRORS = (
    httpx.HTTPError,
    ConnectionError,
    TimeoutError,
    CircuitOpen,
    PermanentError,
    OSError,
    ValueError,
    KeyError,
)


class LiveUnavailable(Exception):
    """A required live backend (metrics) cannot serve this analysis."""


class LiveTelemetry:
    def __init__(
        self,
        endpoints: dict[str, str],
        *,
        budget: QueryBudget | None = None,
        max_traces: int = 30,
        timeout_s: float = 10.0,
        recent: timedelta = timedelta(hours=6),
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.recent = recent
        self.budget = budget or QueryBudget(40, 120.0)
        mk = lambda name: LiveBackend(name, endpoints[name], self.budget, timeout_s=timeout_s, transport=transport)
        self.prom, self.loki, self.tempo = (
            PrometheusQuery(mk("prometheus")),
            LokiQuery(mk("loki")),
            TempoQuery(mk("tempo")),
        )
        self.max_traces = max_traces
        self._keys: tuple[int, int] | None = None

    def queries(self) -> list[dict[str, Any]]:
        return self.prom.backend.queries + self.loki.backend.queries + self.tempo.backend.queries

    def cache_status(self) -> dict[str, dict[str, int]]:
        """Per-run exact-query cache counters per backend (R9 "record counters"), recorded with the run's evidence."""
        return {q.name: q.backend.cache_status() for q in (self.prom, self.loki, self.tempo)}

    def load(self, dataset: str) -> TelemetryBundle:
        state = replay.loaded()
        if not state or state.get("dataset") != dataset:
            raise LookupError(
                f"live stack holds {state.get('dataset') if state else 'nothing'}, not {dataset}; "
                f"run infra/otel/load-dataset.sh first"
            )
        meta = datasets.load(dataset)  # window, context and change events only; telemetry below is live
        start, end, step = meta.window_start, meta.window_end, int(meta.step_seconds or 60)
        offset = timedelta(microseconds=int(state["offset_ns"]) // 1000)
        self._keys = replay.id_keys(state["replay_id"]) if state.get("id_remap") else None
        gaps: list[str] = []
        degraded: list[dict[str, Any]] = []

        series: list[dict[str, Any]] = []
        n_expected = int((end - start).total_seconds() // step)  # the dataset grid excludes `end`
        for m in METRICS:
            try:
                recs = self.prom.range(m, start, end, step, raw_samples=True)
            except (*_BACKEND_ERRORS, QueryBudgetExceeded) as exc:
                raise LiveUnavailable(f"prometheus: {type(exc).__name__}: {str(exc)[:200]}") from exc
            for rec in recs:
                s = {
                    "name": rec["name"],
                    "labels": rec["labels"],
                    "values": rec["values"][:n_expected],
                    "rerun": {
                        "backend": "prometheus",
                        "query": rec["query"],
                        "start": start.isoformat(),
                        "end": end.isoformat(),
                        "step_s": step,
                    },
                }
                if rec["name"] in GAUGES:
                    s["type"] = "gauge"
                series.append(s)

        # logs and traces: the onset-search horizon before the decision time (bounded; 72 h of logs is not needed),
        # filtered to this replay's run tag. The upper bound is the wall clock: Tempo serves recent data from its
        # ingesters only for ranges that reach "now".
        lo = max(start, end - self.recent) + offset
        hi = max(end + offset + timedelta(minutes=2), datetime.now(UTC))
        tag = state["replay_id"]
        logs: list[dict[str, Any]] = []
        try:
            logs = [
                self._unshift_log(r, offset)
                for r in self.loki.search(f'{LOG_SELECTOR} | cha_bagan_replay_id="{tag}"', lo, hi, 500)
            ]
        except (*_BACKEND_ERRORS, QueryBudgetExceeded) as exc:
            self._degrade("loki", "logs", exc, gaps, degraded)

        spans: list[dict[str, Any]] = []
        found: list[dict[str, Any]] = []
        try:
            found = list(self.tempo.search(f'{{ resource.cha_bagan.replay_id = "{tag}" }}', lo, hi, self.max_traces))
        except (*_BACKEND_ERRORS, QueryBudgetExceeded) as exc:
            self._degrade("tempo", "traces", exc, gaps, degraded)
        for i, t in enumerate(found):
            try:
                spans += [self._unshift_span(sp, offset) for sp in self.tempo.get(str(t["trace_id"]))]
            except QueryBudgetExceeded as exc:
                gaps.append(f"traces: query budget spent; {len(found) - i} of {len(found)} traces not fetched ({exc})")
                degraded.append({"adapter": "tempo", "reason": str(exc)[:200]})
                break
            except _BACKEND_ERRORS as exc:
                self._degrade("tempo", "traces", exc, gaps, degraded, missing=f"{len(found) - i} of {len(found)}")
                break
        return TelemetryBundle(
            window_start=start,
            window_end=end,
            decision_time=meta.decision_time,
            provenance="live",
            adapter="live",
            step_seconds=step,
            series=series,
            spans=spans,
            logs=logs,
            changes=meta.changes,
            context=meta.context,
            directory_context=None,
            sources_available=meta.sources_available,
            query_templates={"metric": "{q}", "log": "{q}", "trace": "{q}", "change": "fixture change source: {q}"},
            gaps=gaps,
            degraded=degraded,
            replay_offset_ns=int(state["offset_ns"]),
        )

    @staticmethod
    def _degrade(
        adapter: str,
        signal: str,
        exc: BaseException,
        gaps: list[str],
        degraded: list[dict[str, Any]],
        missing: str | None = None,
    ) -> None:
        reason = f"{type(exc).__name__}: {str(exc)[:200]}"
        gaps.append(
            f"{signal}: {adapter} degraded ({reason})"
            + (f"; {missing} not fetched" if missing else "")
            + "; analysis continues read-only on what was fetched"
        )
        degraded.append({"adapter": adapter, "reason": reason})

    def _unshift_log(self, r: dict[str, Any], offset: timedelta) -> dict[str, Any]:
        """Undo the replay: time shift and ID remap (normalised fields only; `raw` stays as received)."""
        r = dict(r)
        if r.get("time"):
            r["time"] = r["time"] - offset
        if self._keys and r.get("trace_id"):
            r["trace_id"] = replay.xor_id(r["trace_id"], self._keys[0], 128)
        return r

    def _unshift_span(self, sp: dict[str, Any], offset: timedelta) -> dict[str, Any]:
        sp = dict(sp)
        for k in ("start", "end"):
            if sp.get(k):
                sp[k] = sp[k] - offset
        if self._keys:
            sp["trace_id"] = replay.xor_id(sp.get("trace_id"), self._keys[0], 128)
            for k in ("span_id", "parent_span_id"):
                sp[k] = replay.xor_id(sp.get(k), self._keys[1], 64)
        return sp

    def replay_trace_id(self, trace_id: str) -> str:
        """Decision-clock trace ID -> the ID stored in the backend for the loaded replay (for re-runs)."""
        state = replay.loaded() or {}
        if not state.get("id_remap"):
            return trace_id
        return str(replay.xor_id(trace_id, replay.id_keys(state["replay_id"])[0], 128))

    def replay_span_id(self, span_id: str | None) -> str | None:
        state = replay.loaded() or {}
        if not state.get("id_remap") or not span_id:
            return span_id
        return replay.xor_id(span_id, replay.id_keys(state["replay_id"])[1], 64)
