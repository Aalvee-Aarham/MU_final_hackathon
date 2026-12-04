"""Recovery verification (R6, R12, plan.md §8.8): three independent facts, each true, false or unknown.

- cause_removed: the desired state (Git, when the target is Git-managed) and the live value both equal the action's
  target values, and the controller has synced.
- symptom_resolved: the SLI on post-action windows only is back at objective with enough coverage.
- hold: both stay true for the required hold (longer than the controller's revert/reconcile horizon).

An HTTP 200 or an applied receipt is never an input here: only observed post-action state is. Missing data is
`None` (unknown), never `False` or zero, and keeps the incident VERIFYING.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

Fact = bool | None

VERIFIED, FAILED, PENDING = "verified", "failed", "pending"
HOLD_MARGIN = timedelta(minutes=2)
DEFAULT_HOLD = timedelta(minutes=5)


@dataclass(frozen=True, slots=True)
class Window:
    """One post-action SLI window. `good`/`total` are eligible request counts; provenance says where it came from."""

    start: datetime
    end: datetime
    total: int
    good: int
    provenance: str  # measured | simulated
    response_flags: str = "-"  # Envoy flag dominating the window's failures: UO overflow, UH no healthy upstream


@dataclass(frozen=True, slots=True)
class Sample:
    at: datetime
    cause: Fact
    symptom: Fact


@dataclass(frozen=True, slots=True)
class Finding:
    value: Fact
    reason: str
    evidence: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Verdict:
    outcome: str  # verified | failed | pending
    cause_removed: Finding
    symptom_resolved: Finding
    hold: Finding
    regressed: bool = False

    @property
    def provenance(self) -> str:
        return str(self.symptom_resolved.evidence.get("provenance", "unknown"))

    def facts(self) -> dict[str, Fact]:
        return {
            "cause_removed": self.cause_removed.value,
            "symptom_resolved": self.symptom_resolved.value,
            "hold": self.hold.value,
        }


def cause_removed(
    targets: Mapping[str, str | None],
    live: Mapping[str, str | None] | None,
    desired: Mapping[str, str | None] | None,
    synced: Fact,
) -> Finding:
    """targets: field path -> value the action set. live: observed live values (None = cannot observe).
    desired: Git desired values (None = the target is not Git-managed). synced: controller sync confirmed."""
    if not targets:
        return Finding(None, "the action named no target field, so removal cannot be observed")
    if live is None:
        return Finding(None, "live state is not observable")
    wrong_live = {p: (live.get(p), v) for p, v in targets.items() if live.get(p) != v}
    if wrong_live:
        return Finding(False, "live value differs from the action's target", {"live_vs_target": wrong_live})
    if desired is not None:
        wrong_git = {p: (desired.get(p), v) for p, v in targets.items() if desired.get(p) != v}
        if wrong_git:
            # The live fix will be reverted: the desired state still holds the cause.
            return Finding(
                False,
                "Git desired state still holds the cause; a controller will revert the live fix",
                {"desired_vs_target": wrong_git},
            )
        if synced is None:
            return Finding(None, "Git holds the fix but controller sync is not yet confirmed")
        if synced is False:
            return Finding(False, "controller has not applied the desired state")
    return Finding(True, "live (and desired) state equal the action's target", {"target": dict(targets)})


def symptom_resolved(windows: Sequence[Window], applied_at: datetime, objective: float, min_requests: int) -> Finding:
    """Judge only windows that start at or after the effect; the latest one decides."""
    post = [w for w in windows if w.start >= applied_at]
    if not post:
        return Finding(None, "no post-action telemetry yet", {"post_windows": 0})
    last = post[-1]
    ev: dict[str, Any] = {
        "post_windows": len(post),
        "window_start": last.start.isoformat(),
        "window_end": last.end.isoformat(),
        "total": last.total,
        "good": last.good,
        "objective": objective,
        "provenance": last.provenance,
        "response_flags": last.response_flags,
    }
    if last.total < min_requests:
        return Finding(None, f"post-action window has {last.total} requests, below the {min_requests} needed", ev)
    sli = last.good / last.total
    ev["sli"] = round(sli, 6)
    if sli >= objective:
        return Finding(True, f"post-action SLI {sli:.4f} meets objective {objective}", ev)
    return Finding(False, f"post-action SLI {sli:.4f} is below objective {objective}", ev)


def hold(samples: Sequence[Sample], required: timedelta) -> tuple[Finding, bool]:
    """Returns (hold finding, regressed). Regressed: cause and symptom were both true, then one went false."""
    if not samples:
        return Finding(None, "no samples"), False
    ok = [s.cause is True and s.symptom is True for s in samples]
    first_ok = next((i for i, v in enumerate(ok) if v), None)
    regressed = first_ok is not None and any(s.cause is False or s.symptom is False for s in samples[first_ok + 1 :])
    last = samples[-1]
    if last.cause is False or last.symptom is False:
        why = "recovery regressed during the hold" if regressed else "cause or symptom not resolved"
        return Finding(False, why, {"at": last.at.isoformat()}), regressed
    if not ok[-1]:
        return Finding(None, "facts still unknown; hold not started"), regressed
    start = len(ok) - 1
    while start > 0 and ok[start - 1]:
        start -= 1
    held = last.at - samples[start].at
    ev = {
        "held_seconds": int(held.total_seconds()),
        "required_seconds": int(required.total_seconds()),
        "since": samples[start].at.isoformat(),
    }
    if held >= required:
        return Finding(True, f"held {held} (required {required})", ev), regressed
    return Finding(None, f"held {held} of the required {required}", ev), regressed


def required_hold(controllers: Sequence[Mapping[str, Any]], default: timedelta = DEFAULT_HOLD) -> timedelta:
    """Longer than every controller's revert/reconcile horizon (Argo: largest self-heal backoff; Flux: interval)."""
    horizons = [default - HOLD_MARGIN]
    for c in controllers:
        if c.get("self_heal"):
            backoff = c.get("self_heal_backoff_seconds") or [c.get("revert_within_seconds") or 0]
            horizons.append(timedelta(seconds=max(int(b) for b in backoff)))
        interval = c.get("interval") or c.get("reconcile_interval")
        if interval:
            horizons.append(parse_duration(str(interval)))
    return max(horizons) + HOLD_MARGIN


def parse_duration(text: str) -> timedelta:
    """'10m', '90s', '1h' (Flux style). Raises ValueError on anything else."""
    units = {"s": "seconds", "m": "minutes", "h": "hours"}
    text = text.strip()
    if len(text) < 2 or text[-1] not in units or not text[:-1].isdigit():
        raise ValueError(f"unsupported duration {text!r}")
    return timedelta(**{units[text[-1]]: int(text[:-1])})


def verdict(cause: Finding, symptom: Finding, held: Finding, regressed: bool = False) -> Verdict:
    values = (cause.value, symptom.value, held.value)
    if all(v is True for v in values):
        outcome = VERIFIED
    elif any(v is False for v in values):
        outcome = FAILED
    else:
        outcome = PENDING
    return Verdict(outcome, cause, symptom, held, regressed)


REPLAN, REPLAN_LOAD_SHED, ESCALATE = "replan", "replan_load_shed", "escalate"


def failure_route(v: Verdict) -> tuple[str, str]:
    """What a failed verification leads to (plan.md §8.8). Never a blind second attempt of the same action:
    - cause removed but symptom persists with overflow: the load itself keeps the target overloaded (a retry storm),
      so the next step is a held load-shed, not a second revert;
    - cause removed but no healthy upstream (UH): the restored configuration is itself broken; escalate with the
      evidence instead of looping;
    - cause not removed (e.g. a controller reverted the fix): replan, typically through the Git path."""
    if v.cause_removed.value is True and v.symptom_resolved.value is False:
        if v.symptom_resolved.evidence.get("response_flags") == "UH":
            return ESCALATE, "the restored configuration has no healthy upstream (UH); reverting again cannot help"
        return REPLAN_LOAD_SHED, "the cause is removed but the overload persists: shed load, do not revert again"
    if v.regressed:
        return REPLAN, "recovery regressed during the hold (a controller reverted the fix)"
    return REPLAN, "recovery not verified"
