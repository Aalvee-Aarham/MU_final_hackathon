"""R1 honest SLI, burn tiers (plan.md D7) and error budget. Pure stdlib; no scenario knowledge."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, fields


@dataclass(frozen=True, slots=True)
class Request:
    timestamp: int  # seconds after window start (compact fixture convention)
    route: str
    service: str
    outcome: str  # "success" | "error"
    attempt_number: int
    is_canary: bool
    mesh_rejected: bool
    latency_ms: int | None = None


_REQUEST_FIELDS = {f.name for f in fields(Request)}


@dataclass(frozen=True, slots=True)
class ExclusionRule:
    id: str
    field: str
    op: str  # "eq" | "gt"
    value: object
    enabled: bool = True
    metric_match: tuple[tuple[str, str], ...] = ()  # label selector for the metric-series path; () = not observable

    def matches(self, r: Request) -> bool:
        v = getattr(r, self.field)
        return v > self.value if self.op == "gt" else v == self.value

    @classmethod
    def from_config(cls, d: Mapping[str, object]) -> ExclusionRule:
        """{"id": "retried-attempt", "enabled": true, "match": {"attempt_number_gt": 1}, "metric_match": {...}}"""
        match = d["match"]
        if not isinstance(match, Mapping) or len(match) != 1:
            raise ValueError(f"exclusion {d.get('id')}: match must have exactly one condition")
        ((key, value),) = match.items()
        field, op = (key[:-3], "gt") if key.endswith("_gt") else (key, "eq")
        if field not in _REQUEST_FIELDS:
            raise ValueError(f"exclusion {d.get('id')}: unknown field {field}")
        mm = d.get("metric_match") or {}
        if not isinstance(mm, Mapping):
            raise TypeError(f"exclusion {d.get('id')}: metric_match must be a mapping")
        return cls(
            id=str(d["id"]),
            field=field,
            op=op,
            value=value,
            enabled=bool(d.get("enabled", True)),
            metric_match=tuple(sorted((str(k), str(v)) for k, v in mm.items())),
        )

    def explain(self, removed: int) -> str:
        sym = ">" if self.op == "gt" else "="
        return f"removed {removed:,} requests: {self.field} {sym} {self.value}"


@dataclass(frozen=True, slots=True)
class RuleReport:
    id: str
    enabled: bool
    matched: int  # rows this rule matches on its own
    removed: int  # rows it removed in configured order (overlaps counted once)
    error_rate_without: float | None  # every other enabled rule still applied
    burn_without: float | None
    explanation: str


@dataclass(frozen=True, slots=True)
class SloResult:
    objective: float
    population: int
    raw_errors: int
    raw_error_rate: float | None
    eligible: int
    eligible_errors: int
    error_rate: float | None  # None = unknown (no eligible traffic), never 0
    sli: float | None
    burn: float | None
    rules: tuple[RuleReport, ...]
    canary_failure_rate: float | None  # erratum 9: canary users are real users
    shed_rate: float | None  # erratum 9: shed requests are real user failures


def rate(errors: int, total: int) -> float | None:
    return None if total == 0 else errors / total


def burn(error_rate: float | None, objective: float) -> float | None:
    return None if error_rate is None else error_rate / (1 - objective)


def _errors(rows: Iterable[Request]) -> int:
    return sum(1 for r in rows if r.outcome == "error")


def evaluate(
    requests: Sequence[Request], rules: Sequence[ExclusionRule], objective: float, edge_services: frozenset[str]
) -> SloResult:
    if not 0 < objective < 1:
        raise ValueError("objective must be in (0, 1)")
    pop = [r for r in requests if r.service in edge_services]
    active = [x for x in rules if x.enabled]

    def kept(excl: Sequence[ExclusionRule]) -> list[Request]:
        return [r for r in pop if not any(x.matches(r) for x in excl)]

    removed: dict[str, int] = {}
    remaining = pop
    for x in active:
        nxt = [r for r in remaining if not x.matches(r)]
        removed[x.id] = len(remaining) - len(nxt)
        remaining = nxt
    eligible_errors = _errors(remaining)
    err = rate(eligible_errors, len(remaining))

    reports = []
    for x in rules:
        others = kept([o for o in active if o is not x])
        e = rate(_errors(others), len(others))
        reports.append(
            RuleReport(
                x.id,
                x.enabled,
                sum(1 for r in pop if x.matches(r)),
                removed.get(x.id, 0),
                e,
                burn(e, objective),
                x.explain(removed.get(x.id, 0)),
            )
        )
    canary = [r for r in pop if r.is_canary]
    return SloResult(
        objective=objective,
        population=len(pop),
        raw_errors=_errors(pop),
        raw_error_rate=rate(_errors(pop), len(pop)),
        eligible=len(remaining),
        eligible_errors=eligible_errors,
        error_rate=err,
        sli=None if err is None else 1 - err,
        burn=burn(err, objective),
        rules=tuple(reports),
        canary_failure_rate=rate(_errors(canary), len(canary)),
        shed_rate=rate(sum(1 for r in pop if r.mesh_rejected), len(pop)),
    )


# ---- metric-series path (R1: same SLI from labelled counters, never double-counting subgroups) ----------


@dataclass(frozen=True, slots=True)
class MetricSample:
    id: str
    name: str
    labels: Mapping[str, str]
    value: float | None  # None = no data, never zero


@dataclass(frozen=True, slots=True)
class MetricRuleReport:
    id: str
    applied: bool  # False when no series carries the rule's labels (e.g. edge counters count user requests)
    removed_total: float
    removed_errors: float
    derived_from_errors: bool  # totals not split on these labels: removed requests = removed errors (status-like)
    series: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MetricSloResult:
    population: float | None
    errors: float | None
    eligible: float | None
    eligible_errors: float | None
    error_rate: float | None
    sli: float | None
    burn: float | None
    rules: tuple[MetricRuleReport, ...]
    series: tuple[str, ...]  # evidence: every sample ID the numbers came from
    gaps: tuple[dict, ...]


_SCOPE = frozenset({"service", "source"})


def _groups(series: Sequence[MetricSample]) -> dict[frozenset[str], list[MetricSample]]:
    out: dict[frozenset[str], list[MetricSample]] = {}
    for s in series:
        out.setdefault(frozenset(s.labels) - _SCOPE, []).append(s)
    return out


def _population(series: Sequence[MetricSample], name: str, gaps: list[dict]) -> list[MetricSample]:
    """The unlabelled aggregate if present, else exactly one label split. Other splits are only cross-checked."""
    groups = _groups(series)
    if not groups:
        return []
    chosen = groups.get(frozenset()) or groups[min(groups, key=sorted)]
    total = sum(s.value or 0 for s in chosen)
    for keys, g in groups.items():
        if g is not chosen and (t := sum(s.value or 0 for s in g)) != total:
            gaps.append(
                {
                    "kind": "split_mismatch",
                    "metric": name,
                    "split": sorted(keys),
                    "split_sum": t,
                    "chosen_sum": total,
                    "series": [s.id for s in g],
                }
            )
    return chosen


def _matched(series: Sequence[MetricSample], match: tuple[tuple[str, str], ...]) -> list[MetricSample]:
    hits = [s for s in series if all(s.labels.get(k) == v for k, v in match)]
    groups = _groups(hits)  # smallest split carrying the labels, so nested splits are not summed twice
    return groups[min(groups, key=len)] if groups else []


def evaluate_metrics(
    samples: Sequence[MetricSample],
    rules: Sequence[ExclusionRule],
    objective: float,
    edge_services: frozenset[str],
    source: str,
    total_name: str,
    errors_name: str,
) -> MetricSloResult:
    gaps: list[dict] = []
    scoped = [s for s in samples if s.labels.get("service") in edge_services and s.labels.get("source") == source]
    for s in scoped:
        if s.value is None:
            gaps.append({"kind": "no_data", "series": [s.id]})
    scoped = [s for s in scoped if s.value is not None]
    totals = [s for s in scoped if s.name == total_name]
    errs = [s for s in scoped if s.name == errors_name]
    pop_s, err_s = _population(totals, total_name, gaps), _population(errs, errors_name, gaps)
    if not pop_s:
        return MetricSloResult(None, None, None, None, None, None, None, (), (), tuple(gaps))
    pop, err = sum(s.value for s in pop_s), sum(s.value for s in err_s)
    reports, rm_total, rm_err = [], 0.0, 0.0
    # ponytail: rules are assumed disjoint (no series carries two rules' labels); overlap needs joint labels
    for x in (r for r in rules if r.enabled):
        mt, me = _matched(totals, x.metric_match), _matched(errs, x.metric_match)
        if not x.metric_match or not (mt or me):
            reports.append(MetricRuleReport(x.id, False, 0, 0, False, ()))
            continue
        e = sum(s.value for s in me)
        t = sum(s.value for s in mt) if mt else e
        rm_total, rm_err = rm_total + t, rm_err + e
        reports.append(MetricRuleReport(x.id, True, t, e, not mt, tuple(s.id for s in mt + me)))
    eligible, eligible_errors = pop - rm_total, err - rm_err
    er = None if eligible <= 0 else eligible_errors / eligible
    used = {s.id for s in pop_s + err_s} | {i for r in reports for i in r.series}
    return MetricSloResult(
        pop,
        err,
        eligible,
        eligible_errors,
        er,
        None if er is None else 1 - er,
        burn(er, objective),
        tuple(reports),
        tuple(sorted(used)),
        tuple(gaps),
    )


def compare_paths(req: SloResult, met: MetricSloResult) -> dict | None:
    """evidence_gap when the request and metric paths disagree. Both are shown; they are never averaged."""
    if met.eligible is None:
        return {"kind": "metric_path_unavailable", "reason": "no edge total series in scope"}
    if (req.eligible, req.eligible_errors) == (met.eligible, met.eligible_errors):
        return None
    return {
        "kind": "sli_path_disagreement",
        "resolution": "not averaged; both paths shown",
        "request": {"eligible": req.eligible, "eligible_errors": req.eligible_errors, "error_rate": req.error_rate},
        "metric": {
            "eligible": met.eligible,
            "eligible_errors": met.eligible_errors,
            "error_rate": met.error_rate,
            "series": list(met.series),
        },
    }


# ---- burn-rate tiers (plan.md D7) ------------------------------------------------------------

_UNIT_MINUTES = {"m": 1, "h": 60, "d": 1440}


def minutes(spec: str) -> int:
    """'5m' -> 5, '1h' -> 60, '3d' -> 4320."""
    return int(spec[:-1]) * _UNIT_MINUTES[spec[-1]]


@dataclass(frozen=True, slots=True)
class Tier:
    tier: int
    long_min: int
    short_min: int
    factor: float

    @classmethod
    def from_config(cls, d: Mapping[str, object]) -> Tier:
        return cls(int(d["tier"]), minutes(str(d["long"])), minutes(str(d["short"])), float(d["factor"]))


@dataclass(frozen=True, slots=True)
class TierResult:
    tier: int
    long_min: int
    short_min: int
    factor: float
    state: str  # FIRING | NOT_FIRING | INSUFFICIENT_DATA
    decision: str  # page | provisional_page | watch | none
    short_burn: float | None
    long_burn: float | None
    projected_clean_prior: float | None  # erratum 5: clean history before the data
    projected_sustained: float | None  # App. C: the observed rate held for the whole window
    burn_minutes_to_page: float | None  # sustained minutes at the observed burn for this tier to fire


def evaluate_tiers(
    burn_by_window: Mapping[int, float],
    data_minutes: int,
    data_burn: float | None,
    ladder: Sequence[Tier],
    provisional_tier: int = 1,
) -> tuple[TierResult, ...]:
    out = []
    for t in ladder:
        short, long_ = burn_by_window.get(t.short_min), burn_by_window.get(t.long_min)
        if short is not None and short < t.factor:
            state = "NOT_FIRING"  # the AND fails on the short window alone
        elif short is not None and long_ is not None:
            state = "FIRING" if long_ >= t.factor else "NOT_FIRING"
        else:
            state = "INSUFFICIENT_DATA"
        clean = sustained = None
        if long_ is None and data_burn is not None and t.long_min > data_minutes:
            clean, sustained = data_burn * data_minutes / t.long_min, data_burn
        to_page = t.factor * t.long_min / data_burn if data_burn and data_burn >= t.factor else None
        if state == "FIRING":
            decision = "page"
        elif state == "INSUFFICIENT_DATA" and t.tier == provisional_tier and short is not None and short >= t.factor:
            decision = "provisional_page"
        elif state == "INSUFFICIENT_DATA" and sustained is not None and sustained >= t.factor:
            decision = "watch"
        else:
            decision = "none"
        out.append(
            TierResult(
                t.tier, t.long_min, t.short_min, t.factor, state, decision, short, long_, clean, sustained, to_page
            )
        )
    return tuple(out)


# ---- error budget (occurrences) ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Budget:
    window_days: int
    allowed: float
    consumed: int
    remaining: float  # may go negative
    consumed_fraction: float
    estimated: bool  # True when the window population is projected from the observed rate


def budget(
    consumed_failures: int, objective: float, window_requests: float, window_days: int, estimated: bool
) -> Budget:
    allowed = (1 - objective) * window_requests
    return Budget(
        window_days,
        allowed,
        consumed_failures,
        allowed - consumed_failures,
        consumed_failures / allowed if allowed else float("inf"),
        estimated,
    )
