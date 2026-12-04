"""Topology discovery from traces (roadmap #8). Pure functions over span records ({id, span_id, parent_span_id, service,
kind, peer}); no I/O, no config writes. Two signals give a caller -> callee edge:

- parent/child: a span whose parent span belongs to a different service;
- peer: a CLIENT span's peer address (`server.address`), resolved only by exact match on a known service name, either
  the whole host or its first DNS label (`kyc-service.payments.svc.cluster.local` -> `kyc-service`). A similar-looking
  name is never matched (`fx-rates-cache` is not `fx-rates-service`); a peer that matches nothing is listed as unknown.

Every edge keeps its observation count and up to three span IDs as evidence. A configured edge that no span supports
is "not observed", never "wrong": traces are a sample. No spans at all is `no_data`, not an empty topology."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

MAX_EVIDENCE = 3


def _resolve(peer: str | None, known: Collection[str]) -> str | None:
    if not peer:
        return None
    host = peer.split(":", 1)[0]
    if host in known:
        return host
    first = host.split(".", 1)[0]
    return first if first in known else None


def derive(spans: Iterable[Mapping[str, Any]], known: Collection[str]) -> dict[str, Any]:
    rows = list(spans)
    by_id = {s["span_id"]: s for s in rows if s.get("span_id")}
    edges: dict[tuple[str, str], dict[str, Any]] = {}
    unknown: dict[tuple[str, str], int] = defaultdict(int)

    def add(caller: str, callee: str, via: str, evidence: str) -> None:
        if caller == callee or caller not in known or callee not in known:
            return
        e = edges.setdefault(
            (caller, callee), {"caller": caller, "callee": callee, "observations": 0, "via": set(), "evidence": []}
        )
        e["observations"] += 1
        e["via"].add(via)
        if len(e["evidence"]) < MAX_EVIDENCE:
            e["evidence"].append(evidence)

    for s in rows:
        svc, ref = s.get("service"), s.get("id") or s.get("span_id")  # OTLP spans have a span_id and no `id`
        if s.get("kind") == "CLIENT" and s.get("peer"):
            callee = _resolve(s["peer"], known)
            if callee is None:
                if svc in known and str(s["peer"]).split(":", 1)[0] != svc:
                    unknown[(str(s["peer"]), svc)] += 1
            elif svc:
                add(svc, callee, "peer", ref)
        parent = by_id.get(s.get("parent_span_id") or "")
        if parent and svc and parent.get("service") and parent["service"] != svc:
            add(parent["service"], svc, "parent_child", ref)
    return {
        "status": "ok" if rows else "no_data",
        "spans": len(rows),
        "edges": [{**e, "via": sorted(e["via"])} for _, e in sorted(edges.items())],
        "unknown_peers": [{"peer": p, "caller": c, "observations": n} for (p, c), n in sorted(unknown.items())],
    }


def diff(configured: Sequence[Sequence[str]], derived: Mapping[str, Any]) -> dict[str, Any]:
    conf = {(a, b) for a, b in configured}
    seen = {(e["caller"], e["callee"]): e for e in derived["edges"]}
    no_data = derived["status"] == "no_data"
    return {
        "status": derived["status"],
        "confirmed": [e for k, e in seen.items() if k in conf],
        "new": [e for k, e in seen.items() if k not in conf],
        "not_observed": [] if no_data else [list(k) for k in sorted(conf - set(seen))],
        "unknown_peers": derived["unknown_peers"],
        "note": "Proposal only: this never overwrites config/topology.yaml. 'not_observed' means no span supports the "
        "edge in this sample, not that it is wrong.",
    }


def proposed_yaml(d: Mapping[str, Any]) -> str:
    lines = [
        "# PROPOSED additions to config/topology.yaml `edges:` (derived from traces; review before merging, not applied)",
        "edges:",
    ]
    lines += [
        f"  - [{e['caller']}, {e['callee']}]   # {e['observations']} observation(s) via {'+'.join(e['via'])}; "
        f"evidence {', '.join(e['evidence'])}"
        for e in d["new"]
    ]
    return "\n".join(lines) + "\n"
