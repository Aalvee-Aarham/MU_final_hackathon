"""Service directory and call graph (statement §2; plan.md §8.5). Exact identities only. Stdlib only."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Service:
    id: str
    owner: str | None = None
    edge_path: bool = False
    replicas: int | None = None


@dataclass(frozen=True)
class Directory:
    services: Mapping[str, Service]
    edges: frozenset[tuple[str, str]]
    ownership: Mapping[str, Mapping[str, Sequence[str]]] = field(default_factory=dict)
    kinds: Mapping[str, str] = field(default_factory=dict)
    mesh_repos: tuple[str, ...] = ()

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any]) -> Directory:
        services = {
            s["id"]: Service(s["id"], s.get("owner"), bool(s.get("edge_path")), s.get("replicas"))
            for s in cfg.get("services", [])
        }
        edges = frozenset((a, b) for a, b in cfg.get("edges", []))
        gitops = cfg.get("gitops") or {}
        return cls(
            services,
            edges,
            dict(cfg.get("ownership") or {}),
            dict(gitops.get("kinds") or {}),
            tuple(gitops.get("mesh_repos") or ()),
        )

    @classmethod
    def from_partone(cls, context: Mapping[str, Any], base: Directory | None = None) -> Directory:
        """Part I files carry their own directory and a nested edge path: [a, b, [c, d, e]]."""
        services = {
            s["id"]: Service(
                s["id"],
                s.get("owner"),
                bool(s.get("edge_path")),
                (base.services[s["id"]].replicas if base and s["id"] in base.services else None),
            )
            for s in context.get("services", [])
        }
        edges: set[tuple[str, str]] = set()
        prev: list[str] = []
        for hop in context.get("edge_path", []):
            cur = list(hop) if isinstance(hop, list) else [hop]
            edges.update((a, b) for a in prev for b in cur)
            prev = cur
        return cls(
            services,
            frozenset(edges),
            base.ownership if base else {},
            base.kinds if base else {},
            base.mesh_repos if base else (),
        )

    def exists(self, sid: str | None) -> bool:
        return sid is not None and sid in self.services

    def on_edge_path(self, sid: str | None) -> bool:
        return bool(sid) and sid in self.services and self.services[sid].edge_path

    def callers(self, sid: str) -> set[str]:
        return {a for a, b in self.edges if b == sid}

    def affects(self, sid: str | None, failing: set[str]) -> bool:
        """True when a fault in `sid` can surface on one of the failing services: impact flows from callee toward
        callers (toward the edge), never sideways by team or namespace."""
        if not sid or sid not in self.services:
            return False
        seen, todo = set(), [sid]
        while todo:
            s = todo.pop()
            if s in failing:
                return True
            if s in seen:
                continue
            seen.add(s)
            todo.extend(self.callers(s))
        return False

    def replicas(self, sid: str | None) -> int | None:
        return self.services[sid].replicas if sid is not None and sid in self.services else None

    def _owner(self, key: str, match) -> str | None:
        hits = [(svc, len(v)) for svc, own in self.ownership.items() for v in own.get(key, []) if match(v)]
        return max(hits, key=lambda h: h[1])[0] if hits else None

    def owner_of_flag(self, flag: str) -> str | None:
        return self._owner("flag_prefixes", lambda p: flag.startswith(p))

    def owner_of_configmap(self, name: str) -> str | None:
        return self._owner("configmaps", lambda n: n == name)

    def owner_of_image(self, image_name: str) -> str | None:
        owner = self._owner("images", lambda n: n == image_name)
        return owner or (image_name if image_name in self.services else None)
