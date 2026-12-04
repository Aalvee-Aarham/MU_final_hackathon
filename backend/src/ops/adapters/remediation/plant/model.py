"""Simulated plant (R6 post-action data, D16): a seeded, deterministic model of the mesh connection pool and its GitOps
controller. Fixtures end at the decision time, so the plant is the only source of post-action windows; everything it
emits is labelled provenance=simulated and is never counted as measured.

It is a MODEL (ADR-004), calibrated only from stored data, never from scenario labels:
- capacity comes from the pool fields (maxConnections + http1MaxPendingRequests, Envoy defaults 1024 when a field was
  never set); maxConnections <= 0 means no healthy upstream connection (flag UH, 100% rejected);
- demand is solved so the *current* configuration reproduces the observed error fraction;
- retries come from the observed attempt numbers; with retries the offered load is demand x (1 + p + ... + p^R), where
  p is the previous tick's reject fraction, so a retry storm can stay overloaded after the cause is removed.

State is a JSON-serialisable dict so the adapter can persist it in the shared store between worker restarts.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

from ops.domain.facts import SyncWindow
from ops.domain.ladder import POD_SERVING
from ops.domain.verification import parse_duration

MAX_CONNECTIONS = "trafficPolicy.connectionPool.tcp.maxConnections"
MAX_PENDING = "trafficPolicy.connectionPool.http.http1MaxPendingRequests"
ENVOY_DEFAULT = 1024
TICK = timedelta(minutes=1)
KEEP_WINDOWS = 240


def _int(value: Any) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def capacity(fields: Mapping[str, Any]) -> float | None:
    """Concurrent request slots of the pool. 0 = no healthy upstream. None = a field cannot be parsed."""
    conns = ENVOY_DEFAULT if fields.get(MAX_CONNECTIONS) is None else _int(fields.get(MAX_CONNECTIONS))
    pending = ENVOY_DEFAULT if fields.get(MAX_PENDING) is None else _int(fields.get(MAX_PENDING))
    if conns is None or pending is None:
        return None
    if conns <= 0:
        return 0.0
    return float(conns + max(pending, 0))


def _amplification(p: float, retries: int) -> float:
    return sum(p**i for i in range(retries + 1))


def calibrate(
    current: Mapping[str, Any],
    previous: Mapping[str, Any],
    stats: Mapping[str, Any] | None,
    target: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Solve demand from stored request statistics {total, errors, max_attempt, seconds}. Returns the calibration
    with `demand` None when the data cannot identify it (no overload observed, or no data): the plant then emits
    nothing and verification stays unknown rather than inventing a healthy answer."""
    cal: dict[str, Any] = {
        "source": (stats or {}).get("source") or "run request rows",
        "assumption": (stats or {}).get("assumption"),
        "demand": None,
        "rps": None,
        "retries": 0,
        "observed_error_fraction": None,
        "capacity_current": capacity(current),
        "capacity_previous": capacity(previous),
        "predicted_previous_reject": None,
        "reason": None,
    }
    if not stats or not stats.get("total"):
        cal["reason"] = "no stored request rows for this incident's run"
        return cal
    total, errors = int(stats["total"]), int(stats["errors"])
    retries = max(int(stats.get("max_attempt") or 1) - 1, 0)
    e = errors / total
    cal.update(
        rps=total / max(float(stats.get("seconds") or 1.0), 1.0), retries=retries, observed_error_fraction=round(e, 6)
    )
    if (target or {}).get("kind") == "Pod":
        # Replica-failure model: the errors come from one crashing replica while it is in the Service's endpoints,
        # not from pool overload, so no demand is solved; quarantining the pod removes exactly that error fraction.
        cal.update(model="replica-failure v1", demand=0.0, replica_error_fraction=round(e, 6))
        return cal
    pool = MAX_CONNECTIONS in current or MAX_PENDING in current
    retry = any("retries" in str(k) for k in current)
    if current and not pool and not retry and 0 < e < 1:
        # Config-defect model: the change is not a capacity or retry knob (a canary subset label, a rate-limit filter),
        # so pool overload cannot explain the errors. The observed error fraction is tied to the changed fields and is
        # removed when they are back to their previous values. Labelled: no pre-change baseline exists in the data.
        cal.update(
            model="config-defect v1",
            demand=0.0,
            defect_error_fraction=round(e, 6),
            defect_fields={k: previous.get(k) for k in current},
            reason="errors tied to the changed fields; reverting them is assumed to restore the pre-change rate (0)",
        )
        return cal
    c = cal["capacity_current"]
    if c is None:
        cal["reason"] = "current pool fields cannot be parsed"
        return cal
    if c == 0:
        cal["reason"] = "current configuration has no healthy upstream; demand is not identifiable"
        return cal
    if e <= 0 or e >= 1:
        cal["reason"] = "no partial overload observed, so demand is not identifiable from this data"
        return cal
    reject = e ** (1 / (retries + 1))  # a client sees an error only when every attempt is rejected
    demand = c / ((1 - reject) * _amplification(reject, retries))
    cal["demand"] = demand
    cal["predicted_previous_reject"] = _steady_reject(demand, cal["capacity_previous"], retries, 0.0)
    return cal


def _reject(load: float, cap: float) -> float:
    if cap <= 0:
        return 1.0
    return max(0.0, 1.0 - cap / load) if load > 0 else 0.0


def _steady_reject(demand: float, cap: float | None, retries: int, p0: float) -> float | None:
    if cap is None:
        return None
    p = p0
    for _ in range(200):
        p = _reject(demand * _amplification(p, retries), cap)
    return round(p, 6)


def new_state(
    *,
    incident_id: str,
    seed: int,
    start: datetime,
    target: Mapping[str, Any],
    live: Mapping[str, Any],
    desired: Mapping[str, Any] | None,
    calibration: Mapping[str, Any],
    controllers: Sequence[Mapping[str, Any]],
    sync_windows: Sequence[Mapping[str, Any]],
    initial_reject: float | None = None,
) -> dict[str, Any]:
    p0 = initial_reject
    if p0 is None and calibration.get("observed_error_fraction") is not None:
        p0 = float(calibration["observed_error_fraction"]) ** (1 / (int(calibration.get("retries") or 0) + 1))
    return {
        "incident_id": incident_id,
        "seed": seed,
        "model": calibration.get("model") or "pool-capacity/retry-feedback v1",
        "provenance": "simulated",
        "start": start.isoformat(),
        "now": start.isoformat(),
        "tick": 0,
        "target": dict(target),
        "live": dict(live),
        "desired": dict(desired) if desired is not None else None,
        "override_since": None,
        "reverts": 0,
        "synced_revision": None,
        "controllers": [dict(c) for c in controllers],
        "sync_windows": [dict(w) for w in sync_windows],
        "calibration": dict(calibration),
        "p": p0 or 0.0,
        "retries_enabled": True,
        "flags": {},
        "ledger": {},
        "windows": [],
        "controller_events": [],
    }


def _now(state: Mapping[str, Any]) -> datetime:
    return datetime.fromisoformat(state["now"])


def _owning(state: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    t = state["target"]
    loc = "/".join(x for x in (t.get("repository"), t.get("path")) if x).strip("/")
    out = []
    for c in state["controllers"]:
        path = str(c.get("path", "")).strip("/")
        if loc and (loc == path or loc.startswith(path + "/")):
            out.append(c)
    return out


def deny_window(state: Mapping[str, Any], at: datetime) -> tuple[datetime, datetime] | None:
    """The active deny window for an owning controller, or None. An unparseable window holds (returns a window)."""
    names = {c.get("name") for c in _owning(state)}
    for raw in state["sync_windows"]:
        w = SyncWindow.from_mapping(raw)
        if w.kind != "deny" or (w.controller and w.controller not in names):
            continue
        try:
            interval = w.active_interval(at)
        except ValueError:
            return (at, at + timedelta(hours=1))  # cannot evaluate: hold conservatively
        if interval:
            return interval
    return None


def synced(state: Mapping[str, Any]) -> bool | None:
    """True when the live object equals the Git desired state (None when not Git-managed)."""
    desired = state["desired"]
    if desired is None:
        return None
    return all(state["live"].get(k) == v for k, v in desired.items())


def _controller_step(state: dict[str, Any], at: datetime) -> None:
    desired = state["desired"]
    if desired is None:
        return
    drift = {k: (state["live"].get(k), v) for k, v in desired.items() if state["live"].get(k) != v}
    if not drift:
        state["override_since"] = None
        return
    window = deny_window(state, at)
    for c in _owning(state):
        if window:
            last = state["controller_events"][-1] if state["controller_events"] else {}
            if last.get("event") != "sync-skipped" or last.get("until") != window[1].isoformat():
                state["controller_events"].append(
                    {
                        "at": at.isoformat(),
                        "controller": c.get("name"),
                        "event": "sync-skipped",
                        "reason": "deny window active",
                        "until": window[1].isoformat(),
                    }
                )
            return
        if c.get("interval"):  # Flux style: reconcile on the interval boundary
            elapsed = at - datetime.fromisoformat(state["start"])
            if elapsed.total_seconds() % parse_duration(str(c["interval"])).total_seconds() == 0:
                _revert(state, at, c, drift, "reconcile")
                return
        elif c.get("self_heal"):
            since = datetime.fromisoformat(state["override_since"]) if state["override_since"] else at
            backoff = c.get("self_heal_backoff_seconds") or [c.get("revert_within_seconds") or 30]
            wait = int(backoff[min(state["reverts"], len(backoff) - 1)])
            if (at - since).total_seconds() >= wait:
                _revert(state, at, c, drift, "self-heal")
                return
    if state["override_since"] is None:
        state["override_since"] = at.isoformat()


def _revert(state: dict[str, Any], at: datetime, c: Mapping[str, Any], drift: Mapping[str, Any], how: str) -> None:
    state["live"].update(state["desired"])
    state["reverts"] += 1
    state["override_since"] = None
    state["controller_events"].append(
        {
            "at": at.isoformat(),
            "controller": c.get("name"),
            "event": how,
            "reverted": {k: v[0] for k, v in drift.items()},
        }
    )


def tick(state: dict[str, Any], minutes: int = 1) -> list[dict[str, Any]]:
    """Advance the plant and return the windows emitted (one per simulated minute)."""
    out = []
    cal = state["calibration"]
    for _ in range(minutes):
        start = _now(state)
        end = start + TICK
        _controller_step(state, end)
        state["tick"] += 1
        state["now"] = end.isoformat()
        cap = capacity(state["live"])
        if cal.get("demand") is None or cap is None:
            continue  # not identifiable: emit nothing rather than a fabricated window
        retries = int(cal.get("retries") or 0) if state["retries_enabled"] else 0
        demand = float(cal["demand"])
        reject = _reject(demand * _amplification(state["p"], retries), cap)
        state["p"] = reject
        client_error = reject ** (retries + 1)
        extra = float(state["flags"].get("payout_failure") or 0.0)  # X3 drill flag; drives the plant only
        error = min(1.0, client_error + (1 - client_error) * extra)
        replica = float(cal.get("replica_error_fraction") or 0.0) if state["live"].get(POD_SERVING) == "true" else 0.0
        error += (1 - error) * replica
        defect_fields = cal.get("defect_fields") or {}
        defect_live = any(state["live"].get(k) != v for k, v in defect_fields.items())
        defect = float(cal.get("defect_error_fraction") or 0.0) if defect_live else 0.0
        error += (1 - error) * defect
        total = round(float(cal["rps"]) * 60)
        rng = random.Random(f"{state['seed']}:{state['incident_id']}:{state['tick']}")
        noise = rng.gauss(0, math.sqrt(max(total * error * (1 - error), 0.0)))
        errors = min(total, max(0, round(total * error + noise)))
        window = {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "total": total,
            "good": total - errors,
            "reject_fraction": round(reject, 6),
            "response_flags": "UH"
            if cap == 0
            else ("UO" if reject > 0 else ("UC" if replica > 0 or defect > 0 else "-")),
            "retries": retries,
            "live": dict(state["live"]),
            "desired": dict(state["desired"]) if state["desired"] is not None else None,
            "synced": synced(state),
            "provenance": "simulated",
        }
        state["windows"].append(window)
        out.append(window)
    del state["windows"][:-KEEP_WINDOWS]
    return out


def apply_override(state: dict[str, Any], changes: Sequence[Mapping[str, Any]], key: str, at: datetime) -> dict:
    """Out-of-band write to the live object (the effect of roll_back). Returns the receipt; idempotent on `key`."""
    if key in state["ledger"]:
        return state["ledger"][key]
    before = {c["path"]: state["live"].get(c["path"]) for c in changes}
    for c in changes:
        state["live"][c["path"]] = c["desired"]
    if state["desired"] is not None and synced(state) is False:
        state["override_since"] = at.isoformat()
    receipt = {
        "idempotency_key": key,
        "applied_at": at.isoformat(),
        "before": before,
        "after": {c["path"]: c["desired"] for c in changes},
        "channel": "out_of_band",
        "provenance": "simulated",
    }
    state["ledger"][key] = receipt
    return receipt


def apply_shed(state: dict[str, Any], key: str, at: datetime) -> dict:
    """circuit_break / load shed: stop client retries to the target so the offered load falls to demand."""
    if key in state["ledger"]:
        return state["ledger"][key]
    state["retries_enabled"] = False
    receipt = {
        "idempotency_key": key,
        "applied_at": at.isoformat(),
        "effect": "retries shed at the caller",
        "channel": "out_of_band",
        "provenance": "simulated",
    }
    state["ledger"][key] = receipt
    return receipt


def set_desired(state: dict[str, Any], desired: Mapping[str, Any], revision: str) -> None:
    """A merged Git change: the controller will sync it on its next opportunity (deny windows respected)."""
    if state["desired"] is None:
        state["desired"] = {}
    state["desired"].update(desired)
    state["synced_revision"] = revision
    state["override_since"] = state["now"] if synced(state) is False else None


def public(state: Mapping[str, Any]) -> dict[str, Any]:
    """Parameters shown on /platform/status (no ledger internals)."""
    return {
        k: state[k]
        for k in (
            "incident_id",
            "model",
            "provenance",
            "seed",
            "now",
            "tick",
            "live",
            "desired",
            "reverts",
            "calibration",
            "p",
            "retries_enabled",
            "flags",
        )
    }
