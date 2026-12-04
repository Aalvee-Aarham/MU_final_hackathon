"""Correlate stage (plan.md §5.4, R9/R10): from a telemetry bundle to evidence records, an observation set, change
candidates, mechanism findings and per-candidate fits, with every gap listed.

Pure orchestration over domain functions. The bundle comes from a fixture or a live adapter (both fill the same
shape); nothing here knows which dataset, scenario or record ID it is looking at.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from ops.domain import candidates as cand_mod
from ops.domain.candidates import Candidate
from ops.domain.evidence import EvidenceRecord, RunScope, fingerprint, scoped_id
from ops.domain.mechanisms import Finding, Fit, classify, fit_candidate, log_hints
from ops.domain.signals import (
    CounterObs,
    EdgeErrors,
    LatencyObs,
    LogObs,
    Observations,
    SpanObs,
    deltas,
    first_sustained_rise,
    increase,
)
from ops.domain.topology import Directory

ENVOY_COUNTERS = ("envoy_cluster_upstream_cx_overflow", "envoy_cluster_upstream_rq_pending_overflow",
                  "envoy_cluster_upstream_rq_active_overflow")
EJECTIONS = "envoy_cluster_outlier_detection_ejections_active"
_SLICE_LABELS = ("route", "pod", "merchant")


@dataclass
class TelemetryBundle:
    """What an adapter hands the Correlate stage. Counters are cumulative per step (Part II) or window totals
    (Part I `window_metrics`). Spans and logs are already normalised by the OTLP/fixture ACL."""
    window_start: datetime
    window_end: datetime
    decision_time: datetime
    provenance: str  # fixture | live
    adapter: str
    step_seconds: int | None = None
    series: list[dict[str, Any]] = field(default_factory=list)
    window_metrics: list[dict[str, Any]] = field(default_factory=list)
    spans: list[dict[str, Any]] = field(default_factory=list)
    logs: list[dict[str, Any]] = field(default_factory=list)
    changes: list[dict[str, Any]] = field(default_factory=list)
    context: dict[str, Any] = field(default_factory=dict)
    directory_context: dict[str, Any] | None = None
    sources_available: dict[str, str] = field(default_factory=dict)
    query_templates: dict[str, str] = field(default_factory=dict)


@dataclass
class Case:
    scope: RunScope
    directory: Directory
    observations: Observations
    findings: list[Finding]
    candidates: list[Candidate]
    fits: dict[str, Fit]
    onset: datetime | None
    window: tuple[datetime, datetime]
    decision_time: datetime
    sources_searched: dict[str, str]
    evidence_gaps: list[str]
    join_gaps: list[str]
    context: dict[str, Any]
    candidate_alias: dict[str, str] = field(default_factory=dict)  # candidate key -> C#


def _labels(lbl: Mapping[str, Any]) -> str:
    return "{" + ",".join(f'{k}="{v}"' for k, v in sorted(lbl.items())) + "}"


def _cluster_service(cluster: str | None) -> str | None:
    """`outbound|8080||ledger-service.payments.svc.cluster.local` -> `ledger-service` (exact host label)."""
    if not cluster or "||" not in cluster:
        return None
    return cluster.split("||", 1)[1].split(".", 1)[0] or None


def _is_error_series(s: Mapping[str, Any]) -> bool:
    lbl = s.get("labels") or {}
    code = str(lbl.get("response_code", ""))
    return (s.get("name") == "istio_requests_total" and (code.startswith("5") or code == "429")
            and not any(k in lbl for k in _SLICE_LABELS))


def _matcher_reason(name: str, context: Mapping[str, Any]) -> str:
    regexes = ((context.get("proxy_stats_matcher") or {}).get("inclusionRegexps") or [])
    stat = name.replace("envoy_cluster_", "")
    if regexes and not any(re.search(rx, stat) for rx in regexes):
        return f"excluded by proxyStatsMatcher (inclusionRegexps {regexes}); absent, not zero"
    return "not exported by this source; absent, not zero"


@dataclass(frozen=True)
class Tuning:
    lookback: timedelta = timedelta(hours=168)
    onset_search: timedelta = timedelta(hours=6)
    floor: float = 20.0
    ratio: float = 3.0
    latency_threshold_ms: int = 300
    latency_ratio: float = 2.0
    default_window: timedelta = timedelta(minutes=30)

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any]) -> Tuning:
        a = cfg.get("attribution") or {}
        return cls(lookback=timedelta(hours=float(a.get("lookback_hours", 168))),
                   onset_search=timedelta(hours=float(a.get("onset_search_hours", 6))),
                   floor=float(a.get("min_error_increase", 20)), ratio=float(a.get("baseline_ratio", 3.0)),
                   latency_threshold_ms=int(a.get("latency_threshold_ms", 300)),
                   latency_ratio=float(a.get("latency_rise_ratio", 2.0)))


class _SeriesView:
    """Per-minute views over one cumulative series, with a same-minute-yesterday baseline."""

    def __init__(self, s: Mapping[str, Any], step_s: int, start: datetime) -> None:
        self.s, self.values = s, s["values"]
        self.step_s, self.start = step_s, start
        self.per = 86400 // step_s
        if s.get("type") == "gauge":
            self.d: list[float | None] = list(self.values)
        else:
            self.d = deltas(self.values)

    def t(self, i: int) -> datetime:
        return self.start + timedelta(seconds=i * self.step_s)

    def baseline(self) -> list[float | None]:
        out: list[float | None] = []
        for i in range(len(self.d)):
            j = i - self.per
            if j < 5:
                out.append(None)
                continue
            vals = [v for v in self.d[j - 5:j + 6] if v is not None]
            out.append(sum(vals) / len(vals) if vals else None)
        return out


def assemble_case(bundle: TelemetryBundle, *, run_id: str, directory: Directory, tuning: Tuning,
                  incident_id: str | None = None) -> Case:
    scope = RunScope(run_id=run_id, incident_id=incident_id,
                     window=(bundle.window_start.isoformat(), bundle.window_end.isoformat()))
    obs = Observations(protocol=bundle.context.get("protocol"), mesh_mode=bundle.context.get("mesh_mode"),
                       waypoints=list(bundle.context.get("waypoints") or []), floor=tuning.floor,
                       ratio=tuning.ratio, latency_ratio=tuning.latency_ratio)
    gaps: list[str] = []
    onset: datetime | None = None
    win_start, win_end = bundle.decision_time - tuning.default_window, bundle.decision_time
    destination_series: dict[str, tuple[str, bool]] = {}

    if bundle.series and bundle.step_seconds:
        onset, win_start, win_end, ds_gaps = _counters(bundle, scope, obs, tuning, destination_series)
        gaps.extend(ds_gaps)
    elif bundle.window_metrics:
        win_start, win_end = bundle.window_start, bundle.window_end
        onset = bundle.window_start  # Part I: errors are present from the first sample; true onset is not later
        _window_metrics(bundle, scope, obs, destination_series)
        gaps.append("metrics: 5-minute window totals only; no baseline before the window (onset <= window start)")
    else:
        gaps.append("metrics: none available")

    _logs(bundle, scope, obs)
    join_gaps = _spans(bundle, scope, obs)
    if not bundle.spans:
        gaps.append("traces: none available (sampled out or not exported)")
    if not bundle.logs:
        gaps.append("logs: none available for the window")

    # Changes -> evidence -> candidates
    change_dicts = []
    for c in bundle.changes:
        rec = _change_record(c, scope, bundle)
        change_dicts.append({**c, "evidence": rec.alias})
    base_dir = (Directory.from_partone(bundle.directory_context, directory)
                if bundle.directory_context and bundle.directory_context.get("services") else directory)
    if obs.hosts is None and obs.ejections is not None:
        obs.hosts = base_dir.replicas(obs.ejections.upstream)
    cands, searched = cand_mod.generate(change_dicts, base_dir, decision_time=bundle.decision_time,
                                        lookback=tuning.lookback, sources_available=bundle.sources_available)
    for c in cands:
        if c.target is None:
            gaps.append(f"change history: {c.notes[0] if c.notes else 'object unknown'} ({c.change_ref})")
    findings = classify(obs)
    for f in findings:
        for u in f.unavailable:
            gaps.append(f"metrics: {u}")
    fits = {c.key: fit_candidate(c, findings, base_dir, protocol=obs.protocol, onset=onset,
                                 destination_series=destination_series) for c in cands}
    aliases = {c.key: scope.candidates.add_candidate(c.key, {"target": c.target}) for c in cands}
    scope.targets = frozenset(t for t in (c.target for c in cands) if t and not t.startswith(("FeatureFlag/",
                                                                                              "Application/")))
    return Case(scope, base_dir, obs, findings, cands, fits, onset, (win_start, win_end), bundle.decision_time,
                searched, _dedupe(gaps), join_gaps, bundle.context, aliases)


def _dedupe(xs: Sequence[str]) -> list[str]:
    out: list[str] = []
    for x in xs:
        if x not in out:
            out.append(x)
    return out


def _counters(bundle: TelemetryBundle, scope: RunScope, obs: Observations, tuning: Tuning,
              destination_series: dict[str, tuple[str, bool]]):
    step = int(bundle.step_seconds or 60)
    views = [_SeriesView(s, step, bundle.window_start) for s in bundle.series]
    n = max(len(v.values) for v in views)
    end_i = n - 1
    search_from = max(1, end_i - int(tuning.onset_search.total_seconds() // step))
    per_min_floor = max(3.0, tuning.floor / 10)

    # 1) onset = earliest sustained rise of any error-like signal (5xx/429 edge series, Envoy overflow, ejections,
    #    slow-request share); a single blip (one payout failure) is not an onset.
    rises: dict[int, int] = {}
    for k, v in enumerate(views):
        name = v.s["name"]
        if _is_error_series(v.s) or name in ENVOY_COUNTERS:
            r = first_sustained_rise(v.d, search_from, n, baseline=v.baseline(), ratio=tuning.ratio,
                                     floor=per_min_floor)
        elif name == EJECTIONS:
            r = first_sustained_rise(v.d, search_from, n, baseline=v.baseline(), ratio=1.0, floor=1)
        else:
            continue
        if r is not None:
            rises[k] = r
    lat = _latency_views(views)
    lat_rise: int | None = None
    if lat is not None:
        share, base = lat
        lat_rise = first_sustained_rise(share, search_from, n, baseline=base, ratio=tuning.latency_ratio, floor=0.05)
    candidates_i = list(rises.values()) + ([lat_rise] if lat_rise is not None else [])
    onset_i = min(candidates_i) if candidates_i else None
    if onset_i is not None:
        i0 = onset_i - 1
    else:
        i0 = max(0, end_i - int(tuning.default_window.total_seconds() // step))
    per = 86400 // step
    t = views[0].t
    onset = t(onset_i) if onset_i is not None else None
    win = (t(i0), t(end_i))
    gaps: list[str] = []
    rng = (win[0].isoformat(), win[1].isoformat())
    minutes = int((win[1] - win[0]).total_seconds() // 60)

    for k, v in enumerate(views):
        s, name, lbl = v.s, v.s["name"], dict(v.s.get("labels") or {})
        if s.get("type") == "gauge":
            wv = [x for x in v.values[i0 + 1:end_i + 1] if x is not None]
            bv = [x for x in v.values[max(0, i0 + 1 - per):max(0, end_i + 1 - per)] if x is not None]
            win_v, base_v = (max(wv) if wv else None), (max(bv) if bv else None)
            g = sum(1 for x in v.values[i0 + 1:end_i + 1] if x is None)
            inc_desc = f"max {win_v} in window vs max {base_v} same window yesterday"
            query = f"max_over_time({name}{_labels(lbl)}[{minutes}m])"
        else:
            inc = increase(v.values, i0, end_i)
            binc = increase(v.values, i0 - per, end_i - per) if i0 - per >= 0 else None
            win_v, base_v, g = inc.value, (binc.value if binc else None), inc.gaps
            inc_desc = (f"+{int(win_v) if win_v is not None else 'unknown'} in window vs "
                        f"+{int(base_v) if base_v is not None else 'unknown'} same window yesterday"
                        + (f"; {inc.resets} counter reset(s)" if inc.resets else ""))
            query = f"increase({name}{_labels(lbl)}[{minutes}m])"
        if g:
            gaps.append(f"metrics: {g} scrape-gap point(s) inside the window for {name}{_labels(lbl)} "
                        "(unknown, not zero)")
        first = v.t(rises[k]) if k in rises else None
        rec = scope.evidence.add(EvidenceRecord(
            id=scoped_id(scope.run_id, bundle.adapter, f"{name}#{fingerprint(lbl)[:8]}"),
            source_id=f"{name}#{fingerprint(lbl)[:8]}", signal="metric", adapter=bundle.adapter,
            query=bundle.query_templates.get("metric", "{q}").format(q=query), range=rng,
            summary=f"{name}{_labels(lbl)}: {inc_desc}",
            normalized={"name": name, "labels": lbl, "type": s.get("type", "counter"), "window": win_v,
                        "baseline": base_v, "gaps": g, "first_rise": first.isoformat() if first else None,
                        "window_start": rng[0], "window_end": rng[1]},
            raw={"name": name, "labels": lbl, "type": s.get("type", "counter"), "points": len(v.values),
                 "window_values": v.values[i0:end_i + 1]},
            provenance=bundle.provenance, gaps=(f"{g} scrape-gap points",) if g else ()))
        if _is_error_series(s):
            e = EdgeErrors(reporter=str(lbl.get("reporter")), source=lbl.get("source_workload"),
                           destination=str(lbl.get("destination_service")), code=str(lbl.get("response_code")),
                           flags=str(lbl.get("response_flags", "-")), window=win_v, baseline=base_v,
                           evidence=rec.alias, first_rise=first)
            obs.edge_errors.append(e)
            if e.reporter == "destination" and e.code.startswith("5") and e.flags in ("-", ""):
                destination_series[e.destination] = (rec.alias, e.significant(obs.floor, obs.ratio))
        elif name in ENVOY_COUNTERS or name == EJECTIONS:
            co = CounterObs(name, lbl.get("workload"), _cluster_service(lbl.get("cluster")), win_v, base_v,
                            rec.alias, first, "gauge" if s.get("type") == "gauge" else "counter")
            if name == EJECTIONS:
                obs.ejections = co
            else:
                obs.envoy[name] = co
    present = {v.s["name"] for v in views}
    for name in (*ENVOY_COUNTERS, EJECTIONS):
        if name not in present:
            obs.unavailable[name] = _matcher_reason(name, bundle.context)
    if lat is not None:
        _latency_record(views, scope, obs, bundle, i0, end_i, per, rng, minutes, tuning, lat_rise)
    return onset, win[0], win[1], gaps


def _latency_views(views: list[_SeriesView]):
    buckets = [v for v in views if v.s["name"] == "istio_request_duration_milliseconds_bucket"
               and str((v.s.get("labels") or {}).get("le")) == "300"]
    counts = [v for v in views if v.s["name"] == "istio_request_duration_milliseconds_count"]
    if not buckets or not counts:
        return None
    b, c = buckets[0], counts[0]
    share: list[float | None] = []
    roll = 5  # per-minute bucket deltas are noisy; a 5-minute rolling share is stable without hiding a real rise
    for i in range(len(c.d)):
        db = [x for x in b.d[max(0, i - roll + 1):i + 1] if x is not None]
        dc = [x for x in c.d[max(0, i - roll + 1):i + 1] if x is not None]
        share.append(None if not dc or not sum(dc) or len(db) != len(dc) else max(0.0, 1 - sum(db) / sum(dc)))
    base: list[float | None] = []
    per = c.per
    for i in range(len(share)):
        j = i - per
        vals = [x for x in share[max(0, j - 5):j + 6] if x is not None] if j >= 5 else []
        base.append(sum(vals) / len(vals) if vals else None)
    return share, base


def _latency_record(views, scope, obs, bundle, i0, end_i, per, rng, minutes, tuning, lat_rise):
    b = next(v for v in views if v.s["name"] == "istio_request_duration_milliseconds_bucket"
             and str((v.s.get("labels") or {}).get("le")) == "300")
    c = next(v for v in views if v.s["name"] == "istio_request_duration_milliseconds_count")
    lbl = dict(c.s.get("labels") or {})

    def share(a: int, z: int) -> float | None:
        ib, ic = increase(b.values, a, z), increase(c.values, a, z)
        if ib.value is None or not ic.value:
            return None
        return max(0.0, 1 - ib.value / ic.value)

    w, base = share(i0, end_i), (share(i0 - per, end_i - per) if i0 - per >= 0 else None)
    route = lbl.get("route")
    first = b.t(lat_rise) if lat_rise is not None else None
    q = (f"1 - increase(istio_request_duration_milliseconds_bucket{_labels({**lbl, 'le': '300'})}[{minutes}m]) / "
         f"increase(istio_request_duration_milliseconds_count{_labels(lbl)}[{minutes}m])")
    rec = scope.evidence.add(EvidenceRecord(
        id=scoped_id(scope.run_id, bundle.adapter, f"latency_slow_share#{fingerprint(lbl)[:8]}"),
        source_id=f"latency_slow_share#{fingerprint(lbl)[:8]}", signal="metric", adapter=bundle.adapter,
        query=bundle.query_templates.get("metric", "{q}").format(q=q), range=rng,
        summary=(f"share of {route or 'requests'} slower than {tuning.latency_threshold_ms} ms: "
                 f"{_pct(w)} in window vs {_pct(base)} same window yesterday"),
        normalized={"route": route, "threshold_ms": tuning.latency_threshold_ms, "slow_share": w,
                    "baseline_share": base, "first_rise": first.isoformat() if first else None},
        raw={"bucket_labels": dict(b.s.get("labels") or {}), "count_labels": lbl}, provenance=bundle.provenance))
    obs.latency.append(LatencyObs(route, tuning.latency_threshold_ms, w, base, rec.alias, first))


def _pct(x: float | None) -> str:
    return "unknown" if x is None else f"{x * 100:.1f}%"


def _window_metrics(bundle: TelemetryBundle, scope: RunScope, obs: Observations,
                    destination_series: dict[str, tuple[str, bool]]) -> None:
    for m in bundle.window_metrics:
        lbl = dict(m.get("labels") or {})
        name = m["name"]
        rec = scope.evidence.add(EvidenceRecord(
            id=scoped_id(scope.run_id, bundle.adapter, m["id"]), source_id=m["id"], signal="metric",
            adapter=bundle.adapter,
            query=f"{name}{_labels(lbl)} over [{m.get('window_start')}, {m.get('window_end')}]",
            range=(str(m.get("window_start")), str(m.get("window_end"))),
            summary=f"{name}{_labels(lbl)} = {m.get('value')} in the window",
            normalized={"name": name, "labels": lbl, "value": m.get("value"), "kind": "window_total"},
            raw=m, provenance=bundle.provenance))
        if name == "istio_requests_total":
            code = str(lbl.get("response_code", ""))
            if code.startswith("5") or code == "429":
                e = EdgeErrors(str(lbl.get("reporter")), lbl.get("source_workload"),
                               str(lbl.get("destination_service")), code, str(lbl.get("response_flags", "-")),
                               float(m.get("value") or 0), None, rec.alias)
                obs.edge_errors.append(e)
                if e.reporter == "destination" and e.flags in ("-", ""):
                    destination_series[e.destination] = (rec.alias, e.significant(obs.floor, obs.ratio))
        elif name in ENVOY_COUNTERS:
            obs.envoy[name] = CounterObs(name, lbl.get("workload"), _cluster_service(lbl.get("cluster")),
                                         float(m.get("value") or 0), None, rec.alias)
        elif name == EJECTIONS:
            obs.ejections = CounterObs(name, lbl.get("workload"), _cluster_service(lbl.get("cluster")),
                                       float(m.get("value") or 0), None, rec.alias, kind="gauge")


def _logs(bundle: TelemetryBundle, scope: RunScope, obs: Observations) -> None:
    for lg in bundle.logs:
        sid = lg.get("id") or f"log:{fingerprint([lg.get('service'), lg.get('time'), lg.get('text')])[:12]}"
        t = lg.get("time")
        rec = scope.evidence.add(EvidenceRecord(
            id=scoped_id(scope.run_id, bundle.adapter, sid), source_id=sid, signal="log", adapter=bundle.adapter,
            query=bundle.query_templates.get("log", "{q}").format(
                q=f'{{service_name="{lg.get("service")}"}}' + (f" trace_id={lg['trace_id']}" if lg.get("trace_id")
                                                                else "")),
            range=(t.isoformat(), t.isoformat()) if isinstance(t, datetime) else None,
            summary=(f"{lg.get('service')} {lg.get('level')}"
                     + (f" flags={lg['flags']}" if lg.get("flags") not in (None, "-") else "")
                     + f": {str(lg.get('text'))[:140]}"),
            normalized={k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in lg.items() if k != "raw"},
            raw=lg.get("raw", lg), provenance=bundle.provenance, untrusted_text=str(lg.get("text") or "")))
        obs.logs.append(LogObs(lg.get("service"), str(lg.get("level") or ""), str(lg.get("text") or ""),
                               dict(lg.get("attrs") or {}), rec.alias, lg.get("flags")))


def _spans(bundle: TelemetryBundle, scope: RunScope, obs: Observations) -> list[str]:
    join_gaps: list[str] = []
    by_trace: dict[str, list[dict[str, Any]]] = {}
    for sp in bundle.spans:
        by_trace.setdefault(str(sp.get("trace_id")), []).append(sp)
    for sp in bundle.spans:
        sid = sp.get("id") or f"span:{sp.get('span_id')}"
        peer = f" -> {sp['peer']}" if sp.get("peer") else ""
        flags = f" flags={sp['flags']}" if sp.get("flags") not in (None, "-") else ""
        attrs = sp.get("attrs") or {}
        rec = scope.evidence.add(EvidenceRecord(
            id=scoped_id(scope.run_id, bundle.adapter, sid), source_id=sid, signal="trace", adapter=bundle.adapter,
            query=bundle.query_templates.get("trace", "{q}").format(q=f"trace {sp.get('trace_id')}"),
            range=None,
            summary=(f"{sp.get('kind')} span {sp.get('service')}{peer} status={sp.get('status')}{flags}"
                     + (f" {sp['duration_ms']:.0f} ms" if sp.get("duration_ms") is not None else "")
                     + (" ORPHAN (no parent)" if sp.get("orphan") else "")),
            normalized={k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in sp.items()
                        if k not in ("raw", "attrs", "resource")} | {"attrs": attrs},
            raw=sp.get("raw", sp), provenance=bundle.provenance,
            untrusted_text=" ".join(str(v) for v in attrs.values() if isinstance(v, str)) or None))
        obs.spans.append(SpanObs(sp.get("service"), str(sp.get("kind")), sp.get("peer"), sp.get("status"),
                                 sp.get("flags"), sp.get("duration_ms"), bool(sp.get("orphan")),
                                 sp.get("trace_id"), rec.alias))
        if sp.get("orphan"):
            join_gaps.append(f"orphan CLIENT span {rec.alias} ({sp.get('service')}{peer}): parent missing (broken "
                             "traceparent); joined by trace_id and time only")
    failing_client = [s for s in obs.spans if s.kind == "CLIENT" and (s.status or 0) >= 500]
    for s in failing_client:
        siblings = by_trace.get(str(s.trace_id), [])
        if not any(x.get("kind") == "SERVER" and x.get("service") == s.peer for x in siblings):
            join_gaps.append(f"failing CLIENT span {s.evidence} has no {s.peer} SERVER span: consistent with a "
                             "proxy-side rejection; sampling may also explain it")
            break
    return join_gaps


def _change_record(c: Mapping[str, Any], scope: RunScope, bundle: TelemetryBundle) -> EvidenceRecord:
    sid = c.get("id") or f"chg:{c.get('source')}:{fingerprint(c)[:10]}"
    what = (c.get("object") or c.get("path") or c.get("resource") or c.get("flag") or c.get("image")
            or c.get("app") or c.get("name"))
    field_ = c.get("field")
    val = ""
    if field_ or c.get("flag"):
        val = f" {field_ or 'value'} {c.get('previous')}->{c.get('current', c.get('value'))}"
    who = c.get("author") or c.get("user") or c.get("actor") or c.get("initiated_by")
    ref = c.get("sha") or c.get("revision") or c.get("verb") or c.get("event") or ""
    summary = f"{c.get('source')} {ref} {what}{val} by {who} at {c.get('at')}".replace("  ", " ")
    return scope.evidence.add(EvidenceRecord(
        id=scoped_id(scope.run_id, bundle.adapter, sid), source_id=sid, signal="change", adapter=bundle.adapter,
        query=bundle.query_templates.get("change", "{q}").format(q=f"{c.get('source')} {ref or what}"), range=None,
        summary=summary[:240], normalized=dict(c), raw=c, provenance=bundle.provenance,
        untrusted_text=c.get("message") or c.get("note") or None))


def log_hint_summary(case: Case) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for lg in case.observations.logs:
        for h in log_hints(lg.text):
            out.setdefault(h, []).append(lg.evidence)
    return out
