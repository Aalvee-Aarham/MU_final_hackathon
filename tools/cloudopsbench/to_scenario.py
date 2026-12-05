"""Convert Cloud-OpsBench cases (MIT, github.com/LLM4Ops/Cloud-OpsBench) into CHA Part I custom scenarios.

A Cloud-OpsBench case is a Kubernetes snapshot, not a CHA fixture, so part of the telemetry is DERIVED. What is kept
as recorded and what is derived is written into every scenario's `notes` and `description`:

  kept      log lines (warn/error level, inside the window) from raw_data/logs.json, verbatim
            user-facing error counts from raw_data/alert.json, as window-total metric series
            per-service request/error totals and max p90 latency from raw_data/metrics.csv, as window-total series
  derived   request_observations: one row per request, rebuilt per 5 s metrics bucket at the edge (frontend):
            count = round(rps * 5), errors = round(count * (1 - success_rate)), spread evenly inside the bucket;
            latency = the bucket's p50, every tenth request its p90. Route is unknown ("*"). Warm-up rows with
            rps = 0 are dropped.
  absent    trace spans and change records: Cloud-OpsBench has neither, so none are invented. Expect the agent to
            decline attribution and list what is missing; a human can still enter the cause.

The ground-truth label never enters a scenario document (the model must not see it); it is written only to the
sidecar index.json next to the generated files.

  convert: backend/.venv/Scripts/python -I tools/cloudopsbench/to_scenario.py boutique/codedefect/70 ...
  + save : ... --post http://127.0.0.1:8080   (validate with dry_run, then save as custom/cob-<system>-<family>-<n>)
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BENCH = REPO / "runtime" / "bench" / "Cloud-OpsBench" / "benchmark"
OUT = REPO / "runtime" / "bench" / "cob-scenarios"
COLUMNS = ["timestamp", "route", "service", "outcome", "attempt_number", "is_canary", "mesh_rejected", "latency_ms"]
EDGE = "frontend"
BUCKET_S = 5
LOGS_PER_SERVICE = 8
K8S_TS = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-]\d\d:\d\d)\s+(.*)$", re.DOTALL)
LEVEL = re.compile(r'"(?:level|severity)"\s*:\s*"(\w+)"|\[(Error|Warn\w*)\]|^\S+\s+(warn\w*|error)\s', re.IGNORECASE)


def _offset(logs: dict[str, list[str]]) -> timezone:
    """metrics.csv times are naive; the kubelet prefix on application log lines carries the cluster's local offset."""
    for lines in logs.values():
        for line in lines[:5]:
            m = K8S_TS.match(line)
            if m and m[3] != "Z":
                sign = 1 if m[3][0] == "+" else -1
                return timezone(sign * timedelta(hours=int(m[3][1:3]), minutes=int(m[3][4:6])))
    return timezone(timedelta(hours=8))


def _num(v: str | None) -> float | None:
    """An empty metrics cell is a gap: stays None, never 0."""
    return float(v) if v not in (None, "") else None


def _level(payload: str) -> str | None:
    m = LEVEL.search(payload)
    word = next((g for g in m.groups() if g), "").lower() if m else ""
    return "error" if word.startswith(("err", "fatal", "crit")) else "warn" if word.startswith("warn") else None


def convert(case: Path) -> tuple[str, dict, dict]:
    system, family, num = case.parts[-3:]
    slug = f"cob-{system}-{family}-{num}".lower()
    meta = json.loads((case / "metadata.json").read_text(encoding="utf-8"))
    logs = json.loads((case / "raw_data/logs.json").read_text(encoding="utf-8"))
    alert = json.loads((case / "raw_data/alert.json").read_text(encoding="utf-8") or "{}")
    with (case / "raw_data/metrics.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    # drop leading warm-up rows (edge rps == 0); an empty cell later on is a gap and is kept as one
    while rows and _num(rows[0].get(f"{EDGE}-rps")) == 0:
        rows.pop(0)
    if sum(bool(_num(r.get(f"{EDGE}-rps"))) for r in rows) < 10:
        raise ValueError(f"{case}: fewer than 10 metrics rows with traffic at {EDGE}")
    tz = _offset(logs)
    t0 = datetime.fromisoformat(rows[0]["time"]).replace(tzinfo=tz)
    t1 = datetime.fromisoformat(rows[-1]["time"]).replace(tzinfo=tz) + timedelta(seconds=BUCKET_S)

    requests, gaps = [], 0
    for r in rows:
        at = int((datetime.fromisoformat(r["time"]).replace(tzinfo=tz) - t0).total_seconds())
        rps, sr, p50, p90 = (_num(r.get(f"{EDGE}-{k}")) for k in ("rps", "success_rate", "p50latency", "p90latency"))
        if None in (rps, sr, p50, p90):
            gaps += 1  # a bucket with a missing edge value yields no rows rather than guessed ones
            continue
        n, p50, p90 = round(rps * BUCKET_S), round(p50), round(p90)
        e = round(n * (1 - sr))
        for j in range(n):
            err = (j + 1) * e // n > j * e // n  # spread the bucket's errors evenly among its requests
            requests.append([at + j * BUCKET_S // n, "*", EDGE, "error" if err else "success", 1, False, False,
                             p90 if j % 10 == 9 else p50])

    services = sorted({k.rsplit("-", 1)[0] for k in rows[0] if k.endswith("-rps")})
    span = {"window_start": t0.isoformat(), "window_end": t1.isoformat()}
    src = {"source": "cloud-opsbench metrics.csv"}
    series = []
    for s in services:
        pairs = [(_num(r.get(f"{s}-rps")), _num(r.get(f"{s}-success_rate"))) for r in rows]
        pairs = [(q, ok) for q, ok in pairs if q is not None and ok is not None]
        p90s = [v for r in rows if (v := _num(r.get(f"{s}-p90latency"))) is not None]
        total = round(sum(q * BUCKET_S for q, _ in pairs)) if pairs else None  # None = no data, not zero
        errs = round(sum(q * BUCKET_S * (1 - ok) for q, ok in pairs)) if pairs else None
        series += [
            {"name": "http_requests_total", "labels": {"service": s, **src}, **span, "value": total},
            {"name": "http_requests_errors_total", "labels": {"service": s, **src}, **span, "value": errs},
            {"name": "p90_latency_ms_max", "labels": {"service": s, **src}, **span,
             "value": round(max(p90s), 1) if p90s else None},
        ]
    for a in alert.get("alerts") or []:
        labels = {k: str(a.get(k)) for k in ("entry_service", "request_method", "url", "business_action", "raw_error")}
        series.append({"name": "loadgen_request_errors_total",
                       "labels": {**labels, "source": "cloud-opsbench alert.json"}, **span, "value": a.get("occurrences")})
    for i, m in enumerate(series, 1):
        m["id"] = f"MET-COB{i}"

    log_lines = []
    for key, lines in sorted(logs.items()):
        svc, _, container = key.partition(".")
        if container == "previous":
            continue
        kept = 0
        for line in lines:
            m = K8S_TS.match(line)
            if not m or kept >= LOGS_PER_SERVICE:
                continue
            ts = datetime.fromisoformat(m[1] + (m[3] if m[3] != "Z" else "+00:00"))
            level = _level(m[4])
            if level and t0 - timedelta(seconds=60) <= ts <= t1:
                kept += 1
                log_lines.append({"id": f"LOG-COB{len(log_lines) + 1}", "timestamp": ts.astimezone(tz).isoformat(),
                                  "service": svc, "level": level, "message": m[4].strip()[:2000],
                                  "container": container or svc, "source": "cloud-opsbench logs.json"})

    doc = {
        "scenario": slug,
        "title": f"Cloud-OpsBench {system}/{family}/{num}: {meta.get('query', '').strip()}",
        "reading": "corrected",
        "window": {"start": t0.isoformat(), "end": t1.isoformat()},
        "context": {
            "services": [{"id": s, "owner": "unknown", "edge_path": s == EDGE} for s in services],
            "edge_path": [EDGE],
            "declared_emergency_pattern": "^EMERGENCY-",
        },
        "notes": [
            f"Imported from Cloud-OpsBench (MIT, LLM4Ops) case {system}/{family}/{num} by tools/cloudopsbench/to_scenario.py.",
            (
                "Kept as recorded: warn/error log lines in the window (logs.json), user-facing error counts (alert.json), "
                "per-service request/error totals and max p90 latency (metrics.csv)."
            ),
            (
                f"DERIVED: request_observations are rebuilt per {BUCKET_S} s metrics bucket at {EDGE}: count = rps x {BUCKET_S}, "
                "errors = count x (1 - success_rate), spread evenly; latency = bucket p50, every tenth request p90; route unknown ('*')."
            ),
            "ABSENT: Cloud-OpsBench has no trace spans and no change records; none were invented.",
            f"metrics.csv times are local; offset {t0.strftime('%z')} taken from the kubelet log prefix.",
            f"{gaps} of {len(rows)} buckets had a missing {EDGE} value and yield no request rows (gap, not zero traffic).",
        ],
        "request_observations": {
            "columns": COLUMNS,
            "rows": requests,
            "notes": ["timestamp is an integer number of seconds after window.start",
                      "DERIVED from metrics.csv rps/success_rate/p50/p90 per 5 s bucket (see top-level notes)"],
        },
        "metric_series": series,
        "log_lines": log_lines,
        "trace_spans": [],
        "config_revisions": [],
    }
    errors = sum(1 for r in requests if r[3] == "error")
    index = {"slug": slug, "source": f"{system}/{family}/{num}", "ground_truth": meta.get("result"),
             "difficulty": meta.get("difficulty"), "requests": len(requests), "error_share": round(errors / len(requests), 4),
             "log_lines": len(log_lines), "window": doc["window"]}
    return slug, doc, index


def post(api: str, slug: str, doc: dict, description: str, dry_run: bool) -> dict:
    body = {"slug": slug, "title": doc["title"][:120], "description": description, "doc": doc,
            "dry_run": dry_run, "overwrite": True}
    req = urllib.request.Request(f"{api}/scenarios", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Demo-User": "cob-import", "X-Demo-Role": "sre"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"{slug}: {exc.code} {exc.read().decode()[:600]}") from exc


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cases", nargs="+", help="case paths relative to the benchmark dir, e.g. boutique/codedefect/70")
    ap.add_argument("--bench", type=Path, default=BENCH)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--post", metavar="API", help="validate (dry run) then save each scenario through POST /scenarios")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    index = []
    for c in a.cases:
        slug, doc, idx = convert(a.bench / c)
        (a.out / f"{slug}.json").write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
        index.append(idx)
        line = f"{slug}: {idx['requests']} requests, error share {idx['error_share']:.1%}, {idx['log_lines']} log lines"
        if a.post:
            desc = (f"Imported from the public Cloud-OpsBench benchmark (MIT, LLM4Ops), case {idx['source']}. Logs, alert "
                    "counts and metric totals are as recorded; per-request rows are DERIVED from 5 s metrics; no traces or "
                    "change records exist in the source, so attribution is expected to decline. See the scenario notes.")
            pv = post(a.post, slug, doc, desc, dry_run=True)["preview"]
            saved = post(a.post, slug, doc, desc, dry_run=False)
            line += f" | preview: severity {pv['severity']['level']}, {pv['triggers']} triggers, {len(pv['candidates'])} candidates | saved {saved['name']}"
        print(line)
    (a.out / "index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    print(f"wrote {len(index)} scenarios + index.json (ground truth, never in the documents) to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
