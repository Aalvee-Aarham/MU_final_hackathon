"""D8 severity (plan.md §4, §8.5). Signals come from R1 + R3 (5-minute fixtures) or R8 (72 h counters); the rule
is the same for both. Log volume never sets severity: pod signals need metric confirmation (see blast._pods)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .slo import SloResult, TierResult

_PAGE = ("page", "provisional_page")


@dataclass(frozen=True, slots=True)
class Signal:
    scope: str  # edge | subset | health
    kind: str  # availability | latency | canary | pod | route | merchant | shed | dependency | config
    decision: str  # page | provisional_page | watch | degraded | none
    detail: str


@dataclass(frozen=True, slots=True)
class Severity:
    level: str  # SEV-1 | SEV-2 | SEV-3 | NONE | UNATTRIBUTED
    impact: str  # the impact severity, kept alongside UNATTRIBUTED
    reason: str
    provisional: bool = False


def classify(signals: Sequence[Signal], cause_declined: bool = False) -> Severity:
    edge_page = [s for s in signals if s.scope == "edge" and s.decision in _PAGE]
    subset = [s for s in signals if s.decision != "none" and s not in edge_page and s.scope != "health"]
    health = [s for s in signals if s.scope == "health" and s.decision != "none"]
    if edge_page:
        level, why = "SEV-1", edge_page
    elif subset:
        level, why = "SEV-2", subset
    elif health:
        level, why = "SEV-3", health
    else:
        level, why = "NONE", []
    reason = "; ".join(s.detail for s in why) or "no measured impact and no anomaly"
    provisional = bool(edge_page) and all(s.decision == "provisional_page" for s in edge_page)
    if cause_declined:
        return Severity("UNATTRIBUTED", level, f"cause declined; impact {level}: {reason}", provisional)
    return Severity(level, level, reason, provisional)


def signals_from_r1(slo: SloResult, tiers: Sequence[TierResult], blast: Mapping, cfg: Mapping) -> list[Signal]:
    sev = cfg["severity"]
    out = []
    best = next((t for t in tiers if t.decision in _PAGE), None) or next(
        (t for t in tiers if t.decision == "watch"), None
    )
    b = f"{slo.burn:.2f}×" if slo.burn is not None else "unknown"
    if best is not None:
        note = " (assumption: sustained, App. C)" if best.decision == "provisional_page" else ""
        out.append(
            Signal(
                "edge",
                "availability",
                best.decision,
                f"edge user-visible burn {b} → tier {best.tier} {best.decision}{note}",
            )
        )
    elif slo.burn is not None and slo.burn >= sev["degraded_burn"]:
        out.append(Signal("edge", "availability", "degraded", f"user-visible burn {b} without a page"))
    if slo.canary_failure_rate is not None and slo.canary_failure_rate >= sev["subset_failure_rate"]:
        out.append(
            Signal(
                "subset", "canary", "degraded", f"canary {slo.canary_failure_rate:.0%} failing (stable population {b})"
            )
        )
    if slo.shed_rate:
        out.append(Signal("subset", "shed", "degraded", f"mesh local limiter shed {slo.shed_rate:.0%} of requests"))
    for pod, p in blast.get("pods", {}).get("named", {}).items():
        if p["metric_confirmed"] and p["known"]:
            reps = blast["pods"]["replicas"].get(p["service"], {})
            of = (
                f", ready {reps.get('ready'):g} of {reps.get('replicas'):g}"
                if {"ready", "replicas"} <= reps.keys()
                else ""
            )
            out.append(Signal("subset", "pod", "degraded", f"confined to pod {pod}{of}"))
    if not out and blast.get("failure_observed_at"):
        out.append(
            Signal(
                "health",
                "config",
                "degraded",
                f"anomaly on {', '.join(blast['failure_observed_at'])} without measured impact",
            )
        )
    return out


def signals_from_counters(result: Mapping) -> list[Signal]:
    out = []

    def best(r: Mapping | None) -> str:
        ds = [t["decision"] for t in (r or {}).get("tiers", [])]
        return next((d for d in ("page", "watch") if d in ds), "none")

    if (d := best(result.get("availability"))) != "none":
        out.append(Signal("edge", "availability", d, f"availability {d} on the served population"))
    if (d := best(result.get("latency"))) != "none":
        out.append(
            Signal("subset", "latency", d, f"latency-only {d} (availability {best(result.get('availability'))})")
        )
    for name, r in result.get("merchants", {}).items():
        if (d := best(r)) != "none":
            out.append(
                Signal(
                    "subset",
                    "merchant",
                    d,
                    f"merchant {name} {d} while the aggregate is healthy"
                    if not r.get("aggregate_paging")
                    else f"merchant {name} {d}",
                )
            )
    for name, r in result.get("routes", {}).items():
        if (d := best(r)) != "none":
            out.append(Signal("subset", "route", d, f"route {name} {d}"))
    for rej in result.get("rejections", []):
        if rej["recent"] >= rej["min_requests"]:
            lab = rej["labels"]
            out.append(
                Signal(
                    "subset",
                    "dependency",
                    "watch",
                    f"{rej['recent']:g} {lab.get('response_code')} {lab.get('response_flags')} rejections "
                    f"{lab.get('source_workload')}→{lab.get('destination_service')} in "
                    f"{rej['recent_minutes']} min (population unknown, not added)",
                )
            )
    return out


def severity_changed(previous: Severity | None, new: Severity) -> dict | None:
    """Payload for Stream 3's `severity_changed` event, or None when nothing changed."""
    if previous is not None and (previous.level, previous.impact) == (new.level, new.impact):
        return None
    return {
        "from": previous.level if previous else None,
        "to": new.level,
        "impact": new.impact,
        "reason": new.reason,
        "provisional": new.provisional,
    }
