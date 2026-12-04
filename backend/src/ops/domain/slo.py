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

    def matches(self, r: Request) -> bool:
        v = getattr(r, self.field)
        return v > self.value if self.op == "gt" else v == self.value

    @classmethod
    def from_config(cls, d: Mapping[str, object]) -> ExclusionRule:
        """{"id": "retried-attempt", "enabled": true, "match": {"attempt_number_gt": 1}}"""
        match = d["match"]
        if not isinstance(match, Mapping) or len(match) != 1:
            raise ValueError(f"exclusion {d.get('id')}: match must have exactly one condition")
        ((key, value),) = match.items()
        field, op = (key[:-3], "gt") if key.endswith("_gt") else (key, "eq")
        if field not in _REQUEST_FIELDS:
            raise ValueError(f"exclusion {d.get('id')}: unknown field {field}")
        return cls(id=str(d["id"]), field=field, op=op, value=value, enabled=bool(d.get("enabled", True)))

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
