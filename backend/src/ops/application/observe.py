"""Observe use cases (R1, R3, R8): compose the domain over a loaded dataset. Stateless; Stream 3's Observe stage
persists the results as `indicator_computed` and turns `triggers` into incidents."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, replace
from typing import Any

from ops.adapters import config_yaml
from ops.adapters.fixture import advanced, compact
from ops.domain import blast, counters, severity, slo


def r1_preview(
    ds: compact.Dataset,
    cfg: dict[str, Any],
    objective: float | None = None,
    disabled: Sequence[str] = (),
    enabled: Sequence[str] = (),
) -> dict[str, Any]:
    svc_name, svc = next(iter(cfg["services"].items()))
    obj = objective if objective is not None else float(svc["objective"])
    window_days = int(svc["window_days"])
    rules = [
        replace(r, enabled=False) if r.id in disabled else replace(r, enabled=True) if r.id in enabled else r
        for r in config_yaml.exclusion_rules(cfg)
    ]
    result = slo.evaluate(ds.requests, rules, obj, ds.edge_services)
    metric = slo.evaluate_metrics(
        ds.metrics,
        rules,
        obj,
        ds.edge_services,
        str(svc["measured_at"]),
        cfg["sli_metrics"]["total"],
        cfg["sli_metrics"]["errors"],
    )
    gap = slo.compare_paths(result, metric)
    data_min = ds.data_minutes
    tiers = slo.evaluate_tiers(
        {data_min: result.burn} if result.burn is not None else {}, data_min, result.burn, config_yaml.ladder(cfg)
    )
    eligible_per_s = result.eligible / (data_min * 60) if data_min else 0
    bud = slo.budget(result.eligible_errors, obj, eligible_per_s * window_days * 86400, window_days, estimated=True)
    ctx = ds.doc["context"]
    graph = blast.Graph.from_directory(ctx["services"], ctx["edge_path"], ctx.get("pods"))
    b = blast.compute(
        graph, ds.requests, rules, result, ds.metrics, ds.doc.get("log_lines", []), ds.doc.get("trace_spans", [])
    )
    signals = severity.signals_from_r1(result, tiers, b, cfg)
    sev = severity.classify(signals)
    window = {"start": ds.window_start.isoformat(), "end": ds.window_end.isoformat()}
    rid = counters.result_id(
        {"r1": asdict(result), "config": {"objective": obj, "disabled": sorted(disabled), "enabled": sorted(enabled)}}
    )
    triggers = [
        {"service": svc_name, "window": window, "kind": s.kind, "decision": s.decision, "slo_result_id": rid}
        for s in signals
        if s.kind in ("availability", "pod", "canary") and s.decision != "none"
    ]
    return {
        "dataset": ds.name,
        "window": window,
        "slo": asdict(result),
        "slo_metric": asdict(metric),
        "evidence_gaps": [gap, *metric.gaps] if gap else list(metric.gaps),
        "tiers": [asdict(t) for t in tiers],
        "budget": asdict(bud),
        "blast": b,
        "severity": asdict(sev),
        "signals": [asdict(s) for s in signals],
        "triggers": triggers,
        "config": {"objective": obj, "disabled_exclusions": list(disabled), "enabled_exclusions": list(enabled)},
        "labels": {
            "provenance": "fixture",
            "persisted": False,
            "reading": ds.reading,
            "assumptions": [
                "long windows beyond the data use clean-prior and sustained projections (D7)",
                "30-day budget population projected from the observed eligible rate (estimated)",
            ],
        },
    }


def counters_preview(ds: advanced.Dataset, cfg: dict[str, Any]) -> dict[str, Any]:
    result = counters.evaluate_72h(ds.series, cfg, config_yaml.ladder(cfg))
    window = {"start": ds.window_start.isoformat(), "end": ds.window_end.isoformat()}
    signals = severity.signals_from_counters(result)
    return {
        "dataset": ds.name,
        "window": window,
        "step_seconds": ds.step_seconds,
        **result,
        "severity": asdict(severity.classify(signals)),
        "signals": [asdict(s) for s in signals],
        "triggers": counters.anomaly_triggers(result, window),
        "labels": {"provenance": "fixture", "persisted": False, "reading": "advanced (72 h counters)"},
    }
