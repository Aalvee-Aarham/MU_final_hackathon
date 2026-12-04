"""CQRS read side (D13). Projections are a cache of fold(events); rebuild() recomputes them from the ordered event
log and compares checksums with what is stored. Equal checksums are the Event Sourcing proof (plan.md §5.3)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from typing import Any

from ops.domain.incident import fold
from ops.domain.plan import sha256
from ops.domain.ports import TransactionalStore

INCIDENT_PREFIX = "incident:"


def checksum(rows: Iterable[Mapping[str, Any]]) -> str:
    canon = sorted(
        (
            {
                "incident_id": r["incident_id"],
                "status": r["status"],
                "severity": r["severity"],
                "doc": r["doc"],
                "last_seq": r["last_seq"],
            }
            for r in rows
        ),
        key=lambda r: r["incident_id"],
    )
    return sha256(canon)


def rebuild_rows(events: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    streams: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for e in events:
        if e["stream_id"].startswith(INCIDENT_PREFIX):
            streams[e["stream_id"]].append(e)
    rows = []
    for stream_id, evs in streams.items():
        incident_id = stream_id.removeprefix(INCIDENT_PREFIX)
        doc = fold(incident_id, sorted(evs, key=lambda e: e["version"]))
        rows.append(
            {
                "incident_id": incident_id,
                "status": doc["status"],
                "severity": doc["severity"],
                "doc": doc,
                "last_seq": doc["version"],
            }
        )
    return rows


def verify(store: TransactionalStore) -> dict[str, Any]:
    rebuilt = rebuild_rows(store.all_events())
    stored = list(store.projection_rows())
    a, b = checksum(stored), checksum(rebuilt)
    stored_ids = {r["incident_id"] for r in stored}
    rebuilt_ids = {r["incident_id"] for r in rebuilt}
    return {
        "equal": a == b,
        "stored_checksum": a,
        "rebuilt_checksum": b,
        "incidents": len(rebuilt),
        "missing_projection": sorted(rebuilt_ids - stored_ids),
        "orphan_projection": sorted(stored_ids - rebuilt_ids),
    }


def refresh(store: TransactionalStore) -> list[str]:
    """Rewrite the projections that differ from fold(events), e.g. stored before a change to the fold added a field.
    Events are never touched. Each incident is re-folded from the events read in its own transaction; run it with the
    APIs and worker idle (a command committing concurrently would be overwritten by the older fold)."""
    stored = {r["incident_id"]: r for r in store.projection_rows()}
    fixed = []
    for row in rebuild_rows(store.all_events()):
        iid = row["incident_id"]
        if iid in stored and checksum([stored[iid]]) == checksum([row]):
            continue
        with store.transaction() as tx:
            doc = fold(iid, sorted(tx.load(INCIDENT_PREFIX + iid), key=lambda e: e["version"]))
            tx.save_projection(iid, doc["status"], doc["severity"], doc, doc["version"])
        fixed.append(iid)
    return fixed
