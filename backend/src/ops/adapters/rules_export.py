"""Export config/slo.yaml as OpenSLO v1 and Prometheus rules (plan.md §8.2, §23A X4: Sloth-style names).

Semantics documented in the output:
- availability = served population at the edge service (5xx bad), subgroup series (pod/route/merchant) excluded,
  RL and canary excluded; per-merchant is a separate SLO with the low-traffic guard on every alert;
- latency = good events from the threshold bucket over _count;
- every tier alert needs long AND short window >= factor x (1 - objective); `absent()` raises the no-data alert.
Run: uv run python -m ops.adapters.rules_export out_dir
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml

from . import config_yaml

_WINDOWS = ("5m", "30m", "1h", "2h", "6h", "1d", "3d")


def _sel(d: dict[str, Any], extra: str = "") -> str:
    parts = [f'{k}="{v}"' for k, v in d.items()] + ([extra] if extra else [])
    return "{" + ",".join(parts) + "}"


def _signals(cfg: dict[str, Any]) -> dict[str, dict[str, str]]:
    c = cfg["counters"]
    svc = next(iter(cfg["services"]))
    av = c["availability"]
    served = {**av["served"], "destination_service": svc}
    none_sub = ",".join(f'{k}=""' for k in c["subgroup_labels"])
    excl = ",".join(f'{k}!="{v}"' for x in av.get("exclude", []) for k, v in x.items())
    base = _sel(served, ",".join(p for p in (none_sub, excl) if p))
    lat = c["latency"]
    lsel = lat.get("match", {})
    thr = cfg["latency"]["threshold_ms"]
    m = c["merchants"]
    ((bk, bv),) = m["bad"].items()
    return {
        "availability": {
            "bad": f'sum(rate({av["metric"]}{base[:-1]},response_code=~"{av["bad_code"].lstrip("^")}.*"}}[{{w}}]))',
            "total": f"sum(rate({av['metric']}{base}[{{w}}]))",
            "objective": str(cfg["services"][svc]["objective"]),
            "absent": f"{av['metric']}{_sel(served)}",
            "by": "",
        },
        "latency": {
            "bad": (
                f"(sum(rate({lat['count']}{_sel(lsel)}[{{w}}])) - "
                f"sum(rate({lat['bucket']}{_sel(lsel, f'le="{thr}"')}[{{w}}])))"
            ),
            "total": f"sum(rate({lat['count']}{_sel(lsel)}[{{w}}]))",
            "objective": str(cfg["latency"]["objective"]),
            "absent": f"{lat['count']}{_sel(lsel)}",
            "by": "",
        },
        "merchant": {
            "bad": f'sum by ({m["label"]}) (rate({m["metric"]}{{{bk}="{bv}"}}[{{w}}]))',
            "total": f"sum by ({m['label']}) (rate({m['metric']}[{{w}}]))",
            "objective": str(cfg["services"][svc]["objective"]),
            "absent": m["metric"],
            "by": m["label"],
            "volume": f"sum by ({m['label']}) (increase({m['metric']}[{{w}}]))",
        },
    }


def prometheus_rules(cfg: dict[str, Any]) -> dict[str, Any]:
    svc = next(iter(cfg["services"]))
    lt = cfg["low_traffic"]["min_requests"]
    groups = []
    for slo, s in _signals(cfg).items():
        lab = {"sloth_service": svc, "sloth_slo": slo}
        rec = [
            {
                "record": f"slo:sli_error:ratio_rate{w}",
                "expr": f"({s['bad'].replace('{w}', w)}) / ({s['total'].replace('{w}', w)})",
                "labels": lab,
            }
            for w in _WINDOWS
        ]
        rec.append({"record": "slo:objective:ratio", "expr": f"vector({s['objective']})", "labels": lab})
        alerts = []
        for t in cfg["burn_rate_ladder"]:
            thr = f"{t['factor']} * (1 - {s['objective']})"
            sel = _sel(lab)
            expr = (
                f"slo:sli_error:ratio_rate{t['long']}{sel} > {thr} and "
                f"slo:sli_error:ratio_rate{t['short']}{sel} > {thr}"
            )
            if "volume" in s:  # low-traffic guard: a slice pages only with enough requests in the short window
                expr = f"({expr}) and on ({s['by']}) ({s['volume'].replace('{w}', t['short'])} >= {lt})"
            alerts.append(
                {
                    "alert": f"SLOBurnTier{t['tier']}_{slo}",
                    "expr": expr,
                    "labels": {**lab, "severity": t.get("action", "page"), "tier": str(t["tier"])},
                    "annotations": {"summary": f"{svc} {slo} burn >= {t['factor']}x on {t['long']} and {t['short']}"},
                }
            )
        alerts.append(
            {
                "alert": f"SLONoData_{slo}",
                "expr": f"absent({s['absent']})",
                "for": "2m",
                "labels": {**lab, "severity": "page"},
                "annotations": {"summary": f"no data for {slo} (gap, not zero)"},
            }
        )
        groups.append({"name": f"slo-{svc}-{slo}-recording", "rules": rec})
        groups.append({"name": f"slo-{svc}-{slo}-alerts", "rules": alerts})
    return {"groups": groups}


def openslo(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    svc_name, svc = next(iter(cfg["services"].items()))
    method = "Timeslices" if svc.get("budgeting") == "timeslices" else "Occurrences"
    docs: list[dict[str, Any]] = [
        {
            "apiVersion": "openslo/v1",
            "kind": "Service",
            "metadata": {"name": svc_name},
            "spec": {"description": "edge payments service (CHA-BAGAN OPS AI)"},
        }
    ]
    for slo, s in _signals(cfg).items():
        objective: dict[str, Any] = {"target": float(s["objective"])}
        if method == "Timeslices":
            objective |= {
                "timeSliceTarget": cfg["timeslices"]["slice_target"],
                "timeSliceWindow": f"{cfg['timeslices']['slice_minutes']}m",
            }
        good_bad = {
            "bad": {"metricSource": {"type": "Prometheus", "spec": {"query": s["bad"].replace("{w}", "1m")}}},
            "total": {"metricSource": {"type": "Prometheus", "spec": {"query": s["total"].replace("{w}", "1m")}}},
        }
        docs.append(
            {
                "apiVersion": "openslo/v1",
                "kind": "SLO",
                "metadata": {
                    "name": f"{svc_name}-{slo}",
                    "annotations": {
                        "chabagan/semantics": (
                            "per-merchant SLO; slices page only with low_traffic.min_requests"
                            if slo == "merchant"
                            else f"{slo} SLI from the edge served population"
                        )
                    },
                },
                "spec": {
                    "service": svc_name,
                    "budgetingMethod": method,
                    "timeWindow": [{"duration": f"{svc['window_days']}d", "isRolling": True}],
                    "indicator": {
                        "metadata": {"name": f"{svc_name}-{slo}-sli"},
                        "spec": {"ratioMetric": {"counter": True, **good_bad}},
                    },
                    "objectives": [objective],
                },
            }
        )
    return docs


def write(out: Path, cfg: dict[str, Any] | None = None) -> tuple[Path, Path]:
    cfg = cfg or config_yaml.load("slo")
    out.mkdir(parents=True, exist_ok=True)
    rules, slos = out / "prometheus-rules.yaml", out / "openslo.yaml"
    rules.write_text(yaml.safe_dump(prometheus_rules(cfg), sort_keys=False, width=200), encoding="utf-8")
    slos.write_text(yaml.safe_dump_all(openslo(cfg), sort_keys=False, width=200), encoding="utf-8")
    return rules, slos


if __name__ == "__main__":
    for p in write(Path(sys.argv[1] if len(sys.argv) > 1 else "runtime/export")):
        print(p)
