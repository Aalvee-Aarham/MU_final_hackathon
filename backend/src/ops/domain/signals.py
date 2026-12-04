"""Counter arithmetic and the typed observation set the mechanism classifier reads (plan.md §8.2-8.3). Stdlib only.

A null sample is a scrape gap: unknown, never zero, never interpolated. A negative delta is a counter reset: the new
value is the delta. A metric that the proxy does not export (proxyStatsMatcher) is *unavailable* and is listed, not
read as zero.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime


def deltas(values: Sequence[float | None]) -> list[float | None]:
    out: list[float | None] = [None]
    for prev, cur in itertools.pairwise(values):
        if prev is None or cur is None:
            out.append(None)
        else:
            out.append(cur - prev if cur >= prev else cur)
    return out


@dataclass(frozen=True, slots=True)
class Increase:
    value: float | None  # None when every delta in the range is unknown
    gaps: int  # unknown deltas (scrape gaps) inside the range
    resets: int


def increase(values: Sequence[float | None], i0: int, i1: int) -> Increase:
    """Increase over the points (i0, i1], i.e. deltas i0+1..i1. Deltas touching a null point are unknown and are
    excluded (no interpolation); `gaps` counts the null points themselves."""
    total, resets, known = 0.0, 0, 0
    lo, hi = max(i0 + 1, 1), min(i1, len(values) - 1)
    gaps = sum(1 for i in range(lo, hi + 1) if values[i] is None)
    for i in range(lo, hi + 1):
        prev, cur = values[i - 1], values[i]
        if prev is None or cur is None:
            continue
        known += 1
        if cur < prev:
            resets += 1
            total += cur
        else:
            total += cur - prev
    return Increase(total if known else None, gaps, resets)


def first_sustained_rise(
    per_min: Sequence[float | None],
    start: int,
    end: int,
    *,
    baseline: Sequence[float | None],
    ratio: float,
    floor: float,
    persist: int = 3,
    within: int = 5,
) -> int | None:
    """First index in [start, end) where the value beats max(floor, ratio x baseline) and stays above it for at
    least `persist` of the next `within` points (a single blip is not an onset)."""

    def above(i: int) -> bool:
        v = per_min[i]
        if v is None:
            return False
        b = baseline[i] if i < len(baseline) and baseline[i] is not None else 0.0
        return v >= floor and v > ratio * float(b or 0.0)

    for i in range(max(start, 0), min(end, len(per_min))):
        if above(i) and sum(1 for j in range(i, min(i + within, len(per_min))) if above(j)) >= min(persist, end - i):
            return i
    return None


# ---- observation set (what the classifier reads) ----------------------------------------------------------------


@dataclass(frozen=True)
class EdgeErrors:
    """One error series between two services, e.g. 503 UO reported by the caller's sidecar."""

    reporter: str  # source | destination | waypoint
    source: str | None  # caller workload, if labelled
    destination: str  # callee service (exact identity)
    code: str
    flags: str  # Envoy response_flags, "-" when none
    window: float | None  # increase in the analysis window (None = unknown)
    baseline: float | None  # same window one day earlier (None = no baseline available)
    evidence: str  # evidence alias
    first_rise: datetime | None = None

    def significant(self, floor: float, ratio: float) -> bool:
        if self.window is None or self.window < floor:
            return False
        return self.baseline is None or self.window > ratio * self.baseline


@dataclass(frozen=True)
class CounterObs:
    name: str
    workload: str | None
    upstream: str | None  # service parsed from the Envoy cluster name, exactly
    window: float | None
    baseline: float | None
    evidence: str
    first_rise: datetime | None = None
    kind: str = "counter"  # counter | gauge (gauge: window/baseline are maxima)

    def rising(self, floor: float, ratio: float) -> bool:
        if self.window is None or self.window < floor:
            return False
        return self.baseline is None or self.window > ratio * self.baseline


@dataclass(frozen=True)
class LatencyObs:
    route: str | None
    threshold_ms: int
    slow_share: float | None
    baseline_share: float | None
    evidence: str
    first_rise: datetime | None = None


@dataclass(frozen=True)
class LogObs:
    service: str | None
    level: str
    text: str
    attrs: dict
    evidence: str
    response_flags: str | None = None


@dataclass(frozen=True)
class SpanObs:
    service: str | None
    kind: str  # CLIENT | SERVER
    peer: str | None  # callee for a CLIENT span
    status: int | None
    flags: str | None
    duration_ms: float | None
    orphan: bool
    trace_id: str | None
    evidence: str
    attrs: dict = field(default_factory=dict, hash=False, compare=False)  # span attributes (subset, k8s.pod.name...)


@dataclass(frozen=True)
class SubsetObs:
    """Requests and errors of one routed subset (label `rollout` or `subset`) in the window."""

    label: str
    value: str
    errors: float
    total: float
    evidence: tuple[str, ...]

    @property
    def rate(self) -> float | None:
        return self.errors / self.total if self.total else None


@dataclass(frozen=True)
class PodObs:
    """One pod's health from kube-state metrics and logs; None = not observed (never read as healthy)."""

    pod: str
    restarts: float | None = None
    ready: float | None = None
    crash_logs: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()


@dataclass
class Observations:
    protocol: str | None = None
    mesh_mode: str | None = None
    waypoints: list[dict] = field(default_factory=list)
    edge_errors: list[EdgeErrors] = field(default_factory=list)
    envoy: dict[str, CounterObs] = field(default_factory=dict)  # by metric name
    unavailable: dict[str, str] = field(default_factory=dict)  # metric name -> reason
    ejections: CounterObs | None = None
    hosts: int | None = None
    latency: list[LatencyObs] = field(default_factory=list)
    logs: list[LogObs] = field(default_factory=list)
    spans: list[SpanObs] = field(default_factory=list)
    subsets: list[SubsetObs] = field(default_factory=list)
    symptoms: dict[str, tuple[float | None, float | None, tuple[str, ...]]] = field(default_factory=dict)  # service ->
    # (errors, requests, evidence) of its user-visible request series (Part I window totals, no subset/status label)
    pods: dict[str, PodObs] = field(default_factory=dict)
    deployments: dict[str, tuple[float | None, float | None, tuple[str, ...]]] = field(
        default_factory=dict
    )  # ready, spec
    floor: float = 20.0
    ratio: float = 3.0
    latency_ratio: float = 2.0
