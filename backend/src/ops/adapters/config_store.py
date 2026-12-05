"""Versioned SLO config (D24, plan.md §7.1 PATCH /slo/config) in the shared `config_versions` table.

- reads: latest stored version, else the config/slo.yaml baseline (labelled `source: file`); an unreachable store
  is labelled DEGRADED and reads fall back to the baseline, so the Overview keeps working;
- writes: validated patch -> new version row (full merged config + rationale + changes); fail closed with
  DEGRADED_DEPENDENCY when the store is unreachable. Nothing is kept in process memory (two APIs share the DB).
"""

from __future__ import annotations

import atexit
import copy
import functools
import os
from typing import Any

import psycopg
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from ops.domain.errors import DomainError

from . import config_yaml

KIND = "slo"


def _url() -> str | None:
    return os.environ.get("DATABASE_URL")


@functools.lru_cache(maxsize=4)
def _pool(url: str) -> ConnectionPool:
    """Pooled connections per process (a fresh connection per read cost ~40 ms). Connections only; every read still
    goes to the shared table, so both APIs see the same latest version."""
    pool = ConnectionPool(
        url,
        min_size=1,
        max_size=4,
        kwargs={"connect_timeout": 2},
        check=ConnectionPool.check_connection,
        timeout=2,
        open=False,
        name="ops-config",
    )
    pool.open(wait=False)
    atexit.register(pool.close)
    return pool


def _connect(url: str):
    return _pool(url).connection()  # PoolTimeout is a psycopg.OperationalError: the existing fallbacks still apply


def current() -> tuple[dict[str, Any], dict[str, Any]]:
    """(effective config, version metadata)."""
    base = config_yaml.load(KIND)
    url = _url()
    if not url:
        return base, {"source": "file", "version": None, "label": None, "reason": "DATABASE_URL not set"}
    try:
        with _connect(url) as conn:
            row = conn.execute(
                "SELECT id, body, created_by, created_at FROM config_versions WHERE kind = %s ORDER BY id DESC LIMIT 1",
                (KIND,),
            ).fetchone()
    except (psycopg.Error, OSError) as exc:
        return base, {"source": "file", "version": None, "label": "DEGRADED", "reason": f"store: {type(exc).__name__}"}
    if row is None:
        return base, {"source": "file", "version": 0, "label": None, "reason": "no stored version yet"}
    return row[1]["config"], {
        "source": "store",
        "version": row[0],
        "label": None,
        "created_by": row[2],
        "created_at": row[3].isoformat(),
    }


def history(limit: int = 50) -> list[dict[str, Any]]:
    url = _url()
    if not url:
        return []
    try:
        with _connect(url) as conn:
            rows = conn.execute(
                "SELECT id, body, created_by, created_at FROM config_versions WHERE kind = %s ORDER BY id DESC LIMIT %s",
                (KIND, limit),
            ).fetchall()
    except (psycopg.Error, OSError) as exc:
        raise DomainError("DEGRADED_DEPENDENCY", "config store unreachable", type(exc).__name__) from exc
    return [
        {
            "version": r[0],
            "created_by": r[2],
            "created_at": r[3].isoformat(),
            "rationale": r[1].get("rationale"),
            "changes": r[1].get("changes", []),
            "based_on": r[1].get("based_on"),
        }
        for r in rows
    ]


def _num(patch: dict, key: str, lo: float, hi: float, integer: bool = False) -> float | int | None:
    if key not in patch or patch[key] is None:
        return None
    v = patch[key]
    if isinstance(v, bool) or not isinstance(v, int | float) or (integer and not isinstance(v, int)):
        raise DomainError("VALIDATION_ERROR", f"{key} must be {'an integer' if integer else 'a number'}", f"got {v!r}")
    in_range = lo <= v <= hi if integer else lo < v < hi  # integers inclusive, ratios exclusive (0 and 1 invalid)
    if not in_range:
        bounds = f"[{lo}, {hi}]" if integer else f"({lo}, {hi})"
        raise DomainError("VALIDATION_ERROR", f"{key} out of range", f"{key}={v} must be within {bounds}")
    return v


_ALLOWED = {
    "objective",
    "window_days",
    "budgeting",
    "exclusions",
    "latency_threshold_ms",
    "latency_objective",
    "min_requests",
    "min_slices",
    "slice_target",
    "rationale",
    "expected_version",
}


def apply_patch(cfg: dict[str, Any], patch: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Validated merge. Returns (new config, [{path, before, after}]). Unknown keys and values are refused."""
    if unknown := sorted(set(patch) - _ALLOWED):
        raise DomainError("VALIDATION_ERROR", f"unknown field(s): {', '.join(unknown)}", f"allowed: {sorted(_ALLOWED)}")
    new = copy.deepcopy(cfg)
    svc_name = next(iter(new["services"]))
    svc = new["services"][svc_name]
    changes: list[dict[str, Any]] = []

    def put(path: str, holder: dict, key: str, value: Any) -> None:
        if value is not None and holder.get(key) != value:
            changes.append({"path": path, "before": holder.get(key), "after": value})
            holder[key] = value

    put(f"services.{svc_name}.objective", svc, "objective", _num(patch, "objective", 0, 1))
    put(f"services.{svc_name}.window_days", svc, "window_days", _num(patch, "window_days", 1, 90, integer=True))
    if (b := patch.get("budgeting")) is not None and b not in ("occurrences", "timeslices"):
        raise DomainError("VALIDATION_ERROR", "budgeting must be occurrences or timeslices", f"got {b!r}")
    put(f"services.{svc_name}.budgeting", svc, "budgeting", b)
    put("latency.threshold_ms", new["latency"], "threshold_ms", _num(patch, "latency_threshold_ms", 1, 600_000, True))
    put("latency.objective", new["latency"], "objective", _num(patch, "latency_objective", 0, 1))
    put("low_traffic.min_requests", new["low_traffic"], "min_requests", _num(patch, "min_requests", 1, 10**6, True))
    put("low_traffic.min_slices", new["low_traffic"], "min_slices", _num(patch, "min_slices", 1, 1440, True))
    put("timeslices.slice_target", new["timeslices"], "slice_target", _num(patch, "slice_target", 0, 1))
    toggles = patch.get("exclusions") or {}
    if not isinstance(toggles, dict) or not all(isinstance(v, bool) for v in toggles.values()):
        raise DomainError("VALIDATION_ERROR", "exclusions must map exclusion id -> true/false", f"got {toggles!r}")
    by_id = {x["id"]: x for x in new.get("exclusions", [])}
    if unknown := sorted(set(toggles) - set(by_id)):
        raise DomainError(
            "VALIDATION_ERROR", f"unknown exclusion id(s): {', '.join(unknown)}", f"known: {sorted(by_id)}"
        )
    for ex_id, enabled in toggles.items():
        put(f"exclusions.{ex_id}.enabled", by_id[ex_id], "enabled", enabled)
    config_yaml.exclusion_rules(new)  # the same boundary validation the file config gets
    config_yaml.ladder(new)
    return new, changes


def save(patch: dict[str, Any], actor: str) -> dict[str, Any]:
    url = _url()
    if not url:
        raise DomainError(
            "DEGRADED_DEPENDENCY", "config store not configured", "Set DATABASE_URL; the input was not saved."
        )
    rationale = str(patch.get("rationale") or "").strip()
    if not rationale:
        raise DomainError("VALIDATION_ERROR", "rationale is required", "Every config version records why it changed.")
    try:
        with _connect(url) as conn, conn.transaction():
            # one writer at a time across both API instances; the read-modify-write happens under the lock
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('config_versions:slo'))")
            row = conn.execute(
                "SELECT id, body FROM config_versions WHERE kind = %s ORDER BY id DESC LIMIT 1", (KIND,)
            ).fetchone()
            base_version, base = (row[0], row[1]["config"]) if row else (0, config_yaml.load(KIND))
            expected = patch.get("expected_version")
            if expected is not None and expected != base_version:
                raise DomainError(
                    "INVALID_TRANSITION",
                    f"config changed since version {expected}",
                    f"Current version is {base_version}. Reload, review the change, and edit again.",
                )
            new, changes = apply_patch(base, patch)
            if not changes:
                raise DomainError("VALIDATION_ERROR", "no change", "The patch matches the current config.")
            body = {"config": new, "rationale": rationale, "changes": changes, "based_on": base_version}
            (vid,) = conn.execute(
                "INSERT INTO config_versions (kind, body, created_by) VALUES (%s, %s, %s) RETURNING id",
                (KIND, Jsonb(body), actor),
            ).fetchone()
    except (psycopg.OperationalError, OSError) as exc:
        raise DomainError(
            "DEGRADED_DEPENDENCY", "config store unreachable", f"{type(exc).__name__}; not saved"
        ) from exc
    return {"version": vid, "based_on": base_version, "changes": changes, "config": new}
