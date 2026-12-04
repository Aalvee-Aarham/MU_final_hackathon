"""R3 blast radius and retry amplification (plan.md §8.5). Pure stdlib; the graph comes from the service directory.

Impact flows toward the edge only (callee -> callers). Never widened by team, namespace, name similarity or
reverse dependency. IDs not in the directory stay unknown and are never expanded.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise

from .slo import ExclusionRule, MetricSample, Request, SloResult

_CLUSTER = re.compile(r"^outbound\|\d+\|[^|]*\|([^.]+)\.")


@dataclass(frozen=True, slots=True)
class Graph:
    services: frozenset[str]
    edge: frozenset[str]
    callers: Mapping[str, frozenset[str]]  # callee -> direct callers
    pods: Mapping[str, tuple[str, ...]]  # service -> pod names

    @classmethod
    def from_directory(cls, services: Sequence[Mapping], edge_path: Sequence, pods: Mapping | None = None) -> Graph:
        """edge_path = ["gateway-edge", "payments-api", ["ledger-service", ...]]: each level calls the next."""
        levels = [[x] if isinstance(x, str) else list(x) for x in edge_path]
        callers: dict[str, set[str]] = {}
        for up, down in pairwise(levels):
            for callee in down:
                callers.setdefault(callee, set()).update(up)
        return cls(
            frozenset(s["id"] for s in services),
            frozenset(s["id"] for s in services if s.get("edge_path")),
            {k: frozenset(v) for k, v in callers.items()},
            {k: tuple(v) for k, v in (pods or {}).items()},
        )

    def toward_edge(self, service: str) -> list[str]:
        seen, todo = [service], [service]
        while todo:
            for c in sorted(self.callers.get(todo.pop(), ())):
                if c not in seen:
                    seen.append(c)
                    todo.append(c)
        return seen


def _service_of(name: str | None) -> str | None:
    if not name:
        return None
    m = _CLUSTER.match(name)
    return m.group(1) if m else name


def _failing(
    metrics: Sequence[MetricSample], logs: Sequence[Mapping], spans: Sequence[Mapping]
) -> dict[str, list[str]]:
    """service -> evidence IDs that show it failing (or being failed by its proxy)."""
    out: dict[str, list[str]] = {}

    def add(svc: str | None, eid: str) -> None:
        if svc:
            out.setdefault(svc, []).append(eid)

    for s in spans:
        if s.get("status_code") == "ERROR":
            attrs = s.get("attributes", {})
            # a CLIENT span belongs to the caller; the failing side is the callee it names
            add(attrs.get("server.address") if s.get("span_kind") == "CLIENT" else s.get("service"), s["id"])
    for lg in logs:
        if lg.get("level") in ("error", "warn"):
            body = _json(lg.get("message"))
            add(_service_of(lg.get("upstream_cluster")) or body.get("upstream") or lg.get("service"), lg["id"])
    for m in metrics:
        if not m.value:
            continue
        code = m.labels.get("response_code", "")
        if m.name == "istio_requests_total" and code.startswith("5"):
            add(m.labels.get("destination_service"), m.id)
        elif m.name.endswith(("_overflow", "_retry_limit_exceeded")):
            add(_service_of(m.labels.get("cluster")), m.id)
    return out


def _json(text: object) -> dict:
    try:
        v = json.loads(text) if isinstance(text, str) else {}
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}


def _pods(graph: Graph, metrics: Sequence[MetricSample], logs: Sequence[Mapping], spans: Sequence[Mapping]) -> dict:
    known = {p: svc for svc, ps in graph.pods.items() for p in ps}
    named: dict[str, list[str]] = {}
    for lg in logs:
        if p := _json(lg.get("message")).get("pod"):
            named.setdefault(p, []).append(lg["id"])
    for s in spans:
        if p := s.get("attributes", {}).get("k8s.pod.name"):
            named.setdefault(p, []).append(s["id"])
    health: dict[str, dict] = {}
    for m in metrics:
        if "pod" in m.labels and m.name.startswith("kube_pod_"):
            health.setdefault(m.labels["pod"], {})[m.name] = {"value": m.value, "id": m.id}
    replicas: dict[str, dict] = {}
    for m in metrics:
        if m.name in ("kube_deployment_status_replicas_ready", "kube_deployment_spec_replicas"):
            replicas.setdefault(m.labels.get("deployment", "?"), {})[m.name.rsplit("_", 1)[-1]] = m.value
    pods = {}
    for p, ids in named.items():
        h = health.get(p, {})
        confirmed = (
            h.get("kube_pod_status_ready", {}).get("value") == 0
            or (h.get("kube_pod_container_status_restarts_total", {}).get("value") or 0) > 0
        )
        pods[p] = {
            "service": known.get(p),
            "known": p in known,
            "evidence": ids,
            "health": h,
            "metric_confirmed": confirmed,
        }  # D8: log volume alone never sets severity
    return {"named": pods, "replicas": replicas}


def compute(
    graph: Graph,
    requests: Sequence[Request],
    rules: Sequence[ExclusionRule],
    slo: SloResult,
    metrics: Sequence[MetricSample] = (),
    logs: Sequence[Mapping] = (),
    spans: Sequence[Mapping] = (),
) -> dict:
    failing = _failing(metrics, logs, spans)
    observed = sorted(s for s in failing if s in graph.services)  # where failure is seen, not the cause (R2)
    unknown = sorted(s for s in failing if s not in graph.services)
    impacted: list[str] = []
    for s in observed:
        impacted += [x for x in graph.toward_edge(s) if x not in impacted]

    pop = [r for r in requests if r.service in graph.edge]
    subset_rules = [x for x in rules if x.enabled and x.field != "attempt_number"]
    attempts = [r for r in pop if not any(x.matches(r) for x in subset_rules)]
    failed_attempts = sum(1 for r in attempts if r.outcome == "error")
    retries = sum(1 for r in attempts if r.attempt_number > 1)
    logical = sum(1 for r in attempts if r.attempt_number == 1)
    failed_logical = slo.eligible_errors if logical else None  # unknown logical failures -> not computed

    routes: dict[str, dict] = {}
    for r in pop:
        d = routes.setdefault(r.route, {"requests": 0, "errors": 0, "canary_errors": 0, "shed": 0})
        d["requests"] += 1
        d["errors"] += r.outcome == "error" and not r.is_canary and not r.mesh_rejected and r.attempt_number == 1
        d["canary_errors"] += r.outcome == "error" and r.is_canary
        d["shed"] += r.mesh_rejected
    counters = {
        m.name: {"value": m.value, "id": m.id} for m in metrics if m.name.startswith("envoy_cluster_upstream_rq")
    }
    return {
        "failure_observed_at": observed,
        "services": impacted,
        "unknown": unknown,
        "evidence": {s: failing[s] for s in observed},
        "routes": {k: v for k, v in routes.items() if v["errors"] or v["canary_errors"] or v["shed"]},
        "pods": _pods(graph, metrics, logs, spans),
        "merchants": {},
        "merchants_known": False,  # compact fixtures carry no merchant dimension
        "user_visible": {
            "requests": slo.eligible,
            "errors": slo.eligible_errors,
            "error_rate": slo.error_rate,
            "budget_charged_on": slo.eligible_errors,
        },
        "internal": {
            "attempts": len(attempts),
            "failed_attempts": failed_attempts,
            "attempt_error_rate": failed_attempts / len(attempts) if attempts else None,
            "retries": retries,
            "retry_fraction": retries / len(attempts) if attempts else None,
            "logical_requests": logical or None,
            "failed_logical": failed_logical,
            "attempts_per_failed": failed_attempts / failed_logical if failed_logical else None,
            "load_amplification": len(attempts) / (len(attempts) - retries) if len(attempts) > retries else None,
        },
        "amplification_counters": counters,
        "subsets": {"canary": {"failure_rate": slo.canary_failure_rate}, "shed": {"rate": slo.shed_rate}},
    }
