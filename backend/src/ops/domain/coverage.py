"""Does the confirmed cause explain all the observed impact? Pure; no I/O.

A failing service is explained when a fault in the cause's service can surface on it along the call graph
(Directory.affects: impact flows from callee toward callers, never sideways by team or namespace). Whatever is left is
reported as a possible second fault, so a confirmed cause never implies that everything else is healthy. The cause's
service comes from its target: an exact service name, else the ownership catalog (flag prefix, ConfigMap, image).
No recorded impact, or a cause that maps to no service, is `unknown`, never "explained"."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

from .topology import Directory


def cause_service(target: Mapping[str, Any] | None, directory: Directory) -> str | None:
    if not target:
        return None
    name, kind = str(target.get("name") or ""), str(target.get("kind") or "")
    if directory.exists(name):
        return name
    if kind == "FeatureFlag":
        return directory.owner_of_flag(name)
    if kind == "ConfigMap":
        return directory.owner_of_configmap(name)
    return directory.owner_of_image(name) if kind in ("Deployment", "Rollout") else None


def assess(failing: Collection[str], target: Mapping[str, Any] | None, directory: Directory) -> dict[str, Any]:
    svc = cause_service(target, directory)
    known = sorted(s for s in failing if directory.exists(s))
    outside = sorted(s for s in failing if not directory.exists(s))
    base = {"cause_service": svc, "failing": sorted(failing), "outside_directory": outside}
    if not failing:
        return {
            **base,
            "status": "unknown",
            "explained": [],
            "unexplained": [],
            "note": "no impact locations recorded for this incident; coverage cannot be assessed",
        }
    if svc is None:
        return {
            **base,
            "status": "unknown",
            "explained": [],
            "unexplained": [],
            "note": "the confirmed cause does not map to a known service; coverage cannot be assessed",
        }
    explained = [s for s in known if directory.affects(svc, {s})]
    unexplained = [s for s in known if s not in explained] + outside
    if not unexplained:
        return {
            **base,
            "status": "explained",
            "explained": explained,
            "unexplained": [],
            "note": f"every failing service is reachable from {svc} along the call graph",
        }
    return {
        **base,
        "status": "possible_second_fault",
        "explained": explained,
        "unexplained": unexplained,
        "note": f"{', '.join(unexplained)} show failures that a fault in {svc} cannot explain along the call graph: "
        "investigate a possible second fault before calling them healthy",
    }
