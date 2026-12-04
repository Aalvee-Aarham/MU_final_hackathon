"""R8 72-hour evaluator on cumulative 1-minute counters (plan.md §8.2). Pure stdlib; all selectors come from config.

Point i is at start + i*60 s. Increment policy (declared, reported as `gap_policy`):
- delta[i] = v[i] - v[j], j = the last non-null point before i; a negative delta is a counter reset, so delta = v[i];
- a null point is a scrape gap: its minute has no increment (unknown, never zero) and coverage drops;
- the increment that spans a gap is attributed to the first point after it ("carry_forward"), never spread.
Gauges (type=gauge) are read as is and never differenced.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise

from .slo import Tier, burn, evaluate_tiers
from .slo import minutes as to_min

GAP_POLICY = "carry_forward"


@dataclass(frozen=True, slots=True)
class Series:
    name: str
    labels: Mapping[str, str]
    values: Sequence[float | None]
    kind: str = "counter"  # counter | gauge


def increments(s: Series) -> list[float | None]:
    if s.kind == "gauge":
        return list(s.values)
    out: list[float | None] = [None]  # point 0 has no prior sample: coverage starts at 1
    last: float | None = s.values[0] if s.values else None
    for v in s.values[1:]:
        if v is None:
            out.append(None)
            continue
        out.append(None if last is None else (v if v < last else v - last))
        last = v
    return out


def gaps(s: Series) -> list[dict]:
    runs, start = [], None
    for i, v in enumerate([*s.values, 0]):
        if v is None and start is None:
            start = i
        elif v is not None and start is not None:
            runs.append({"from_point": start, "to_point": i - 1, "minutes": i - start})
            start = None
    return runs


def _matches(labels: Mapping[str, str], sel: Mapping[str, str]) -> bool:
    return all(labels.get(k) == str(v) for k, v in sel.items())


def select(
    series: Sequence[Series],
    name: str,
    sel: Mapping[str, str],
    subgroup_labels: Sequence[str],
    slice_label: str | None = None,
) -> list[Series]:
    """Disjoint series only: the aggregate set excludes every series that carries a subgroup label
    (pod, route, merchant…); a slice set keeps only series carrying that one subgroup label."""
    out = []
    for s in series:
        if s.name != name or not _matches(s.labels, sel):
            continue
        carried = {k for k in subgroup_labels if k in s.labels}
        if (slice_label is None and not carried) or (slice_label is not None and carried == {slice_label}):
            out.append(s)
    return out


@dataclass(frozen=True, slots=True)
class Minutes:
    """Per-minute good/total increments (None = gap minute)."""

    good: list[float | None]
    total: list[float | None]

    def window(self, end: int, minutes: int) -> tuple[float, float, int]:
        lo = max(1, end - minutes + 1)
        g = t = 0.0
        covered = 0
        for i in range(lo, end + 1):
            if self.total[i] is None:
                continue
            covered += 1
            g += self.good[i] or 0
            t += self.total[i]
        return g, t, covered


def _sum(series: Sequence[Series]) -> list[float | None]:
    if not series:
        return []
    cols = [increments(s) for s in series]
    return [None if any(c[i] is None for c in cols) else sum(c[i] for c in cols) for i in range(len(cols[0]))]


def _availability(
    series: Sequence[Series],
    name: str,
    sel: Mapping[str, str],
    bad_code: str,
    exclude: Sequence[Mapping[str, str]],
    sub: Sequence[str],
    slice_label: str | None = None,
    code_label: str = "response_code",
) -> dict[str, Minutes]:
    picked = [s for s in select(series, name, sel, sub, slice_label) if not any(_matches(s.labels, x) for x in exclude)]
    groups: dict[str, list[Series]] = {}
    for s in picked:
        groups.setdefault(s.labels.get(slice_label, "") if slice_label else "", []).append(s)
    bad = re.compile(bad_code)
    out = {}
    for key, ss in groups.items():
        tot = _sum(ss)
        good = _sum([s for s in ss if not bad.search(s.labels.get(code_label, ""))])
        out[key] = Minutes(good or [0.0 if t is not None else None for t in tot], tot)
    return out


def _merchants(series: Sequence[Series], name: str, label: str, bad: Mapping[str, str]) -> dict[str, Minutes]:
    groups: dict[str, list[Series]] = {}
    for s in series:
        if s.name == name and label in s.labels:
            groups.setdefault(s.labels[label], []).append(s)
    return {k: Minutes(_sum([s for s in ss if not _matches(s.labels, bad)]), _sum(ss)) for k, ss in groups.items()}


def _latency(series: Sequence[Series], cfg: Mapping) -> tuple[Minutes | None, dict]:
    lat = cfg["counters"]["latency"]
    thr = str(cfg["latency"]["threshold_ms"])
    buckets = [s for s in series if s.name == lat["bucket"] and _matches(s.labels, lat.get("match", {}))]
    counts = [s for s in series if s.name == lat["count"] and _matches(s.labels, lat.get("match", {}))]
    at_thr = [s for s in buckets if s.labels.get("le") == thr]
    if not at_thr or not counts:
        return None, {"valid": False, "reason": f"no le={thr} bucket or _count series (threshold must be a bucket)"}
    grouped: dict[str, list[Series]] = {}
    for s in buckets:
        grouped.setdefault(s.labels["le"], []).append(s)
    by_le = {le: _sum(ss) for le, ss in grouped.items()}
    order = sorted(by_le, key=lambda le: float("inf") if le == "+Inf" else float(le))
    good, total = by_le[thr], _sum(counts)
    tol = float(lat.get("bucket_tolerance", 0.01))
    end = len(total) - 1
    windows = {}
    for w in _WINDOWS:  # consistency per evaluation window: independently scraped buckets jitter minute to minute
        lo = max(1, end - to_min(w) + 1)
        sums = [sum(x for x in by_le[le][lo : end + 1] if x) for le in order]
        cnt = sum(x for x in total[lo : end + 1] if x)
        mono = all(a <= b * (1 + tol) for a, b in pairwise(sums))
        inf_ok = "+Inf" not in by_le or (cnt > 0 and abs(sums[-1] - cnt) / cnt <= tol)
        windows[w] = {"valid": mono and inf_ok, "monotonic": mono, "inf_matches_count": inf_ok}
    clamped = [None if g is None or t is None else min(g, t) for g, t in zip(good, total, strict=True)]
    return Minutes(clamped, total), {
        "valid": all(v["valid"] for v in windows.values()),
        "threshold_ms": int(thr),
        "les": order,
        "tolerance": tol,
        "windows": windows,
    }


_WINDOWS = ("5m", "30m", "1h", "2h", "6h", "1d", "3d")


def _evaluate(m: Minutes, objective: float, ladder: Sequence[Tier], end: int, cfg: Mapping, guard: bool) -> dict:
    strategy = cfg["services_budgeting"]
    ts = cfg["timeslices"]
    rates, burns = {}, {}
    for w in _WINDOWS:
        n = to_min(w)
        if strategy == "timeslices":
            g, t, cov = _timeslice_window(m, end, n, float(ts["slice_target"]))
        else:
            g, t, cov = m.window(end, n)
        er = None if t == 0 else (t - g) / t
        rates[w] = {"good": g, "total": t, "error_rate": er, "covered_minutes": cov, "minutes": n}
        burns[n] = burn(er, objective)
    tiers = evaluate_tiers({k: v for k, v in burns.items() if v is not None}, end, None, ladder)
    lt = cfg["low_traffic"]
    out_tiers = []
    for t in tiers:
        d = {
            "tier": t.tier,
            "long_min": t.long_min,
            "short_min": t.short_min,
            "factor": t.factor,
            "state": t.state,
            "decision": t.decision,
            "short_burn": t.short_burn,
            "long_burn": t.long_burn,
            "time_to_page_min": None,
        }
        s, lg = t.short_burn, t.long_burn
        if t.state == "NOT_FIRING" and s is not None and lg is not None and s >= t.factor > lg:
            # D7: short window already burning, long window not yet -> recorded watch, never silence.
            # ponytail: linear estimate assuming the short burn is sustained; ignores diurnal traffic weighting
            d["decision"], d["time_to_page_min"] = "watch", (t.factor - lg) * t.long_min / (s - lg)
        if guard and d["decision"] == "page":
            short = rates[next(w for w in _WINDOWS if to_min(w) == t.short_min)]
            failing = sum(
                1 for i in range(max(1, end - t.short_min + 1), end + 1) if m.total[i] and (m.good[i] or 0) < m.total[i]
            )
            if short["total"] < lt["min_requests"] or failing < lt["min_slices"]:
                d["decision"], d["low_traffic"] = "low_traffic", {"requests": short["total"], "failing_slices": failing}
        out_tiers.append(d)
    return {
        "objective": objective,
        "strategy": strategy,
        "windows": rates,
        "tiers": out_tiers,
        "paging": any(t["decision"] == "page" for t in out_tiers),
    }


def _timeslice_window(m: Minutes, end: int, minutes: int, target: float) -> tuple[float, float, int]:
    g = t = 0
    covered = 0
    for i in range(max(1, end - minutes + 1), end + 1):
        if m.total[i] is None:
            continue
        covered += 1
        if m.total[i] > 0:
            t += 1
            g += 1 if (m.good[i] or 0) / m.total[i] >= target else 0
    return g, t, covered


def _timeline(m: Minutes, step: int) -> list[dict]:
    out = []
    for lo in range(1, len(m.total), step):
        g, t, cov = m.window(min(lo + step - 1, len(m.total) - 1), step)
        out.append({"point": lo, "error_rate": None if t == 0 else (t - g) / t, "total": t, "coverage": cov / step})
    return out


def evaluate_72h(series: Sequence[Series], cfg: Mapping, ladder: Sequence[Tier]) -> dict:
    """{"availability", "latency", "merchants", "routes", "rejections", "gaps", "tiers", "no_data"} for the edge
    service in `cfg["services"]` at the last point (decision time = window end)."""
    c = cfg["counters"]
    svc_name, svc = next(iter(cfg["services"].items()))
    cfg = {**cfg, "services_budgeting": svc.get("budgeting", "occurrences")}
    sub, av = c["subgroup_labels"], c["availability"]
    n_points = max((len(s.values) for s in series), default=0)
    end = n_points - 1
    obj = float(svc["objective"])
    step = int(c.get("timeline_step_min", 15))

    served = {**av["served"], "destination_service": svc_name}
    agg = _availability(series, av["metric"], served, av["bad_code"], av.get("exclude", []), sub).get("")
    availability = None
    if agg:
        availability = _evaluate(agg, obj, ladder, end, cfg, guard=True)
        availability["population"] = (
            f"proxy: {av['metric']} reporter={served.get('reporter')} at {svc_name} (no gateway series in the data)"
        )
        availability["timeline"] = _timeline(agg, step)

    lat_m, lat_info = _latency(series, cfg)
    latency = {"validity": lat_info}
    if lat_m:
        latency |= _evaluate(lat_m, float(cfg["latency"]["objective"]), ladder, end, cfg, guard=True)
        latency["timeline"] = _timeline(lat_m, step)

    routes = {}
    for route, m in _availability(
        series, av["metric"], served, av["bad_code"], av.get("exclude", []), sub, slice_label=c["routes"]["label"]
    ).items():
        routes[route] = _evaluate(m, obj, ladder, end, cfg, guard=True)
    merchants = {}
    mc = c["merchants"]
    for merchant, m in _merchants(series, mc["metric"], mc["label"], mc["bad"]).items():
        merchants[merchant] = _evaluate(m, obj, ladder, end, cfg, guard=True)
        merchants[merchant]["aggregate_paging"] = bool(availability and availability["paging"])

    rej_sel = {**av["rejected"], "source_workload": svc_name}
    rejections = []
    for s in select(series, av["metric"], rej_sel, sub):
        if re.search(av["bad_code"], s.labels.get("response_code", "")):
            inc = increments(s)
            short = ladder[0].short_min
            rejections.append(
                {
                    "labels": dict(s.labels),
                    "count_72h": sum(x for x in inc if x),
                    "recent": sum(x for x in inc[-short:] if x),
                    "recent_minutes": short,
                    "min_requests": cfg["low_traffic"]["min_requests"],
                    "added_to_availability": False,
                    "reason": "client-side rejections have no matching served population; shown, not added",
                }
            )

    all_gaps = []
    seen = set()
    for s in series:
        for g in gaps(s):
            key = (g["from_point"], g["to_point"])
            if key not in seen:
                seen.add(key)
                all_gaps.append({**g, "series_example": s.name, "increment_policy": GAP_POLICY})
    no_data = {
        "alert": "absent",
        "firing": any(s.values and s.values[-1] is None for s in series),
        "history": [{"fired_at_point": g["from_point"], "cleared_at_point": g["to_point"] + 1} for g in all_gaps],
    }
    tiers = {"availability": availability["tiers"] if availability else [], "latency": latency.get("tiers", [])}
    return {
        "service": svc_name,
        "decision_point": end,
        "gap_policy": GAP_POLICY,
        "availability": availability,
        "latency": latency,
        "routes": routes,
        "merchants": merchants,
        "rejections": rejections,
        "gaps": all_gaps,
        "no_data": no_data,
        "tiers": tiers,
    }


def result_id(result: object) -> str:
    """Content hash of an SLO result: the same inputs and config always give the same id."""
    return "slo:" + hashlib.sha256(json.dumps(result, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _decision(r: Mapping | None) -> str | None:
    ds = {t["decision"] for t in (r or {}).get("tiers", [])}
    return "page" if "page" in ds else "watch" if "watch" in ds else None


def anomaly_triggers(result: Mapping, window: Mapping[str, str]) -> list[dict]:
    """Observe-stage triggers for Stream 3: one per signal that pages or is on watch (D7: never silence).
    Dependency rejections trigger on count alone (no matching population, so no rate is claimed)."""
    base = {"service": result["service"], "window": dict(window), "slo_result_id": result_id(result)}
    out = []
    for kind in ("availability", "latency"):
        if d := _decision(result.get(kind)):
            out.append({**base, "kind": kind, "decision": d})
    for name, r in result.get("merchants", {}).items():
        if d := _decision(r):
            out.append({**base, "kind": "merchant", "merchant": name, "decision": d})
    for rej in result.get("rejections", []):
        if rej["recent"] >= rej["min_requests"]:
            out.append(
                {
                    **base,
                    "kind": "dependency",
                    "labels": rej["labels"],
                    "decision": "watch",
                    "recent_count": rej["recent"],
                    "recent_minutes": rej["recent_minutes"],
                }
            )
    return out
