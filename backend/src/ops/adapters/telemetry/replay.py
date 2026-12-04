"""Replay a dataset's OTLP traces and logs into the Collector, shifted so the window ends "now" (plan.md §11.1, D6).

The shift is a whole number of minutes so the 1-minute grid survives, and it is recorded in
`runtime/telemetry/loaded.json`; the live adapters subtract it again, so replay-clock times never leak into decisions.
Counters are backfilled with their original timestamps (offset 0) by `infra/otel/load-dataset.sh`.
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..fixture.datasets import path_for
from ..paths import REPO_ROOT

STATE = REPO_ROOT / "runtime" / "telemetry" / "loaded.json"
REPLAY_ATTR = "cha_bagan.replay_id"  # run tag on every replayed resource, so two replays never mix (D22)


def id_keys(replay_id: str) -> tuple[int, int]:
    """Per-replay XOR keys for trace (128-bit) and span (64-bit) IDs. Replaying the same file twice would otherwise
    send the same IDs twice, and the trace backend merges them into one corrupted trace."""
    h = hashlib.sha256(replay_id.encode()).digest()
    return int.from_bytes(h[:16], "big"), int.from_bytes(h[16:24], "big")


def xor_id(value: str | None, key: int, bits: int) -> str | None:
    """Reversible: xor_id(xor_id(x, k), k) == x. Empty/missing IDs stay empty."""
    if not value:
        return value
    return format(int(value, 16) ^ key, f"0{bits // 4}x")


def _remap(payload: dict[str, Any], key: str, items: str, replay_id: str) -> dict[str, Any]:
    tkey, skey = id_keys(replay_id)
    for res in payload.get(key, []) or []:
        for scope in res.get("scopeSpans" if key == "resourceSpans" else "scopeLogs", []) or []:
            for rec in scope.get(items, []) or []:
                rec["traceId"] = xor_id(rec.get("traceId"), tkey, 128)
                for k in ("spanId", "parentSpanId"):
                    if k in rec:
                        rec[k] = xor_id(rec.get(k), skey, 64)
    return payload


def _tag(payload: dict[str, Any], key: str, replay_id: str) -> dict[str, Any]:
    """Add the replay run tag as a resource attribute; every original attribute is kept untouched."""
    for res in payload.get(key, []) or []:
        attrs = res.setdefault("resource", {}).setdefault("attributes", [])
        attrs.append({"key": REPLAY_ATTR, "value": {"stringValue": replay_id}})
    return payload


def _shift(obj: Any, delta_ns: int) -> Any:
    if isinstance(obj, dict):
        return {
            k: (str(int(v) + delta_ns) if k.endswith("UnixNano") and isinstance(v, str) and v else _shift(v, delta_ns))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_shift(x, delta_ns) for x in obj]
    return obj


def _post(url: str, body: dict[str, Any]) -> int:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=15) as r:  # local Collector endpoint from config
        return int(r.status)


def replay(dataset: str, otlp_endpoint: str, *, now_ns: int | None = None) -> dict[str, Any]:
    doc = json.loads(Path(path_for(dataset)).read_text(encoding="utf-8"))
    if "otlp" not in doc:
        raise ValueError(f"{dataset} has no OTLP payload (Part I files are fixture-only)")
    end_ns = int(datetime.fromisoformat(doc["window"]["end"]).timestamp() * 1e9)
    now = time.time_ns() if now_ns is None else now_ns
    minute = 60 * 10**9
    offset_ns = ((now - end_ns) // minute) * minute  # whole minutes; data ends within the last minute
    replay_id = f"{dataset.replace('/', '-')}-{now // 10**9}"
    traces = _remap(
        _tag(_shift(doc["otlp"].get("traces") or {}, offset_ns), "resourceSpans", replay_id),
        "resourceSpans",
        "spans",
        replay_id,
    )
    logs = _remap(
        _tag(_shift(doc["otlp"].get("logs") or {}, offset_ns), "resourceLogs", replay_id),
        "resourceLogs",
        "logRecords",
        replay_id,
    )
    status = {}
    if traces.get("resourceSpans"):
        status["traces"] = _post(otlp_endpoint.rstrip("/") + "/v1/traces", traces)
    if logs.get("resourceLogs"):
        status["logs"] = _post(otlp_endpoint.rstrip("/") + "/v1/logs", logs)
    spans = sum(len(ss.get("spans", [])) for rs in traces.get("resourceSpans", []) for ss in rs.get("scopeSpans", []))
    records = sum(
        len(sl.get("logRecords", [])) for rl in logs.get("resourceLogs", []) for sl in rl.get("scopeLogs", [])
    )
    state = {
        "dataset": dataset,
        "replay_id": replay_id,
        "replay_attribute": REPLAY_ATTR,
        "id_remap": "xor-sha256",
        "offset_ns": offset_ns,
        "offset_minutes": offset_ns // minute,
        "replayed_at": datetime.now(UTC).isoformat(),
        "otlp_endpoint": otlp_endpoint,
        "http_status": status,
        "spans_sent": spans,
        "log_records_sent": records,
        "counters_offset_ns": 0,
    }
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return state


def loaded() -> dict[str, Any] | None:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
