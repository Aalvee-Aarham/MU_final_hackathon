"""Live-stack smoke test + API latency percentiles, through the load balancer (stack up via scripts/demo-up.sh).

    uv run --project backend python scripts/smoke_latency.py                 # smoke + one real run + latency
    uv run --project backend python scripts/smoke_latency.py --no-run        # skip the run (no LLM call)
    uv run --project backend python scripts/smoke_latency.py -n 500 --rps 40

Smoke: health, both APIs answer behind the LB, platform not degraded, role check (manager cannot start a run), and one
real replay run -> incident opened -> attribution, timed. Latency: GET endpoints interleaved, paced under the LB rate
limit (50 req/s per client) so the limiter never delays a request; p50/p95/p99/max per endpoint. One new connection per
request (no keep-alive), so numbers include the local TCP connect. Writes artifacts/evidence/smoke-latency-<ts>/.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRE = {"X-Demo-User": "alice.sre", "X-Demo-Role": "sre"}
MANAGER = {"X-Demo-User": "farid.manager", "X-Demo-Role": "manager"}
PENDING = {"DETECTED", "ATTRIBUTING"}
DECIDED = {"cause_attributed", "cause_declined"}


def call(base: str, path: str, method: str = "GET", body: dict | None = None, headers: dict | None = None):
    """-> (status, ms, json-or-None, response headers). Never raises on HTTP errors."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers={**SRE, **(headers or {})})
    if data:
        req.add_header("Content-Type", "application/json")
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw, status, hdrs = r.read(), r.status, r.headers
    except urllib.error.HTTPError as e:
        raw, status, hdrs = e.read(), e.code, e.headers
    except OSError:
        return 0, (time.perf_counter() - t) * 1000, None, {}
    ms = (time.perf_counter() - t) * 1000
    try:
        return status, ms, json.loads(raw), hdrs
    except ValueError:
        return status, ms, None, hdrs


def smoke(base: str, dataset: str | None) -> list[dict]:
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))

    for p in ("/healthz", "/readyz"):
        s, ms, _, _ = call(base, p)
        check(f"GET {p} -> 200", s == 200, f"{s}, {ms:.0f} ms")
    seen = {call(base, "/readyz")[3].get("X-Instance-Id") for _ in range(12)}
    seen.discard(None)
    check("LB spreads across both APIs", len(seen) >= 2, ", ".join(sorted(seen)) or "no X-Instance-Id header")
    s, _, st, _ = call(base, "/platform/status")
    st = st or {}
    check("platform not degraded", s == 200 and st.get("degraded") == [], str(st.get("degraded")))
    tel = st.get("telemetry") or {}
    check("own telemetry exported to Collector", tel.get("collector_up") is True, str(tel.get("exporter")))
    chain = [c.get("model") for c in (st.get("llm") or {}).get("chain") or []]
    check("LLM chain configured", bool(chain), " -> ".join(chain))
    for p in ("/incidents?limit=5", "/slo", "/datasets", "/runs?limit=5"):
        s, ms, _, _ = call(base, p)
        check(f"GET {p} -> 200", s == 200, f"{ms:.0f} ms")
    s, _, _, _ = call(base, "/runs", "POST", {"dataset": "corrected/A"}, MANAGER)
    check("manager cannot start a run (403)", s == 403, str(s))
    s, _, _, _ = call(base, "/incidents/INC-doesnotexist")
    check("unknown incident -> 404", s == 404, str(s))

    if dataset:
        t0 = time.perf_counter()
        s, _, run, _ = call(base, "/runs", "POST", {"source": "fixture", "dataset": dataset})
        check(f"POST /runs {dataset} -> 202", s == 202, str((run or {}).get("run_id")))
        if s == 202:
            inc_id = "INC-" + run["run_id"].removeprefix("R-")
            opened = done = None
            doc: dict = {}
            while time.perf_counter() - t0 < 180:
                s, _, d, _ = call(base, f"/incidents/{inc_id}")
                if s == 200:
                    doc = d or {}
                    opened = opened or time.perf_counter() - t0
                    # the agent only proposes: status stays ATTRIBUTING until a human confirms, so "done" is the event
                    if any(h.get("type") in DECIDED for h in doc.get("history") or []):
                        done = time.perf_counter() - t0
                        break
                time.sleep(0.5)
            check("incident opened", opened is not None, f"{inc_id} after {opened or 0:.1f} s")
            hist = doc.get("history") or []
            decided = [h["type"] for h in hist if h.get("type") in DECIDED]
            check("agent proposed or declined a cause", done is not None, f"{decided} after {done or 0:.1f} s")
            steps = [h.get("payload") or {} for h in hist if h.get("type") == "agent_step"]
            detail = next((h.get("payload") or {} for h in hist if h.get("type") == "attribution_detail"), {})
            llm = bool(steps) and all(p.get("adapter") == "llm" and p.get("ai") for p in steps)
            check(
                "every agent step was a real LLM call, no fallback",
                llm and detail.get("fallback_used") is False,
                "; ".join(f"{p.get('role')}={p.get('model')} {p.get('duration_ms')} ms" for p in steps),
            )
            check(
                "status awaits human confirmation", doc.get("status") in PENDING | {"NEEDS_REVIEW"}, doc.get("status")
            )
    return checks


def pct(xs: list[float]) -> dict:
    if len(xs) < 2:
        return {"n": len(xs)}
    q = statistics.quantiles(xs, n=100, method="inclusive")
    return {"n": len(xs), "p50": q[49], "p95": q[94], "p99": q[98], "max": max(xs), "mean": statistics.fmean(xs)}


def latency(base: str, paths: list[str], n: int, rps: float, workers: int) -> dict:
    for p in paths:  # warm-up, not counted
        for _ in range(3):
            call(base, p)
    jobs = [p for _ in range(n) for p in paths]  # interleaved: every endpoint sees the same conditions
    t0 = time.perf_counter()

    def one(ij: tuple[int, str]):
        i, p = ij
        wait = t0 + i / rps - time.perf_counter()
        if wait > 0:
            time.sleep(wait)
        s, ms, _, _ = call(base, p)
        return p, s, ms

    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(one, enumerate(jobs)))
    wall = time.perf_counter() - t0
    out = {}
    for p in paths:
        rows = [(s, ms) for q, s, ms in res if q == p]
        codes = Counter(s for s, _ in rows)
        out[p] = {**pct([ms for s, ms in rows if s == 200]), "status": dict(codes), "errors": len(rows) - codes[200]}
    allok = [ms for _, s, ms in res if s == 200]
    out["ALL"] = {**pct(allok), "errors": len(res) - len(allok), "achieved_rps": len(res) / wall}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8080")
    ap.add_argument("--dataset", default="advanced/I", help="dataset for the end-to-end run")
    ap.add_argument("--no-run", action="store_true", help="skip the end-to-end run (no LLM call)")
    ap.add_argument("-n", type=int, default=200, help="requests per endpoint")
    ap.add_argument("--rps", type=float, default=40.0, help="total request rate (LB limit is 50/s per client)")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()

    print(f"SMOKE  {a.base}")
    checks = smoke(a.base, None if a.no_run else a.dataset)
    items = (call(a.base, "/incidents?limit=1")[2] or {}).get("items") or []
    paths = ["/healthz", "/readyz", "/platform/status", "/incidents?limit=50", "/slo", "/datasets", "/runs?limit=30"]
    if items:
        paths.insert(4, f"/incidents/{items[0]['incident_id']}")
    print(f"\nLATENCY  {a.n} req/endpoint, {a.rps:g} req/s total, {a.workers} workers, via LB")
    lat = latency(a.base, paths, a.n, a.rps, a.workers)
    print(f"  {'endpoint':<34}{'p50':>8}{'p95':>8}{'p99':>8}{'max':>8}  errors")
    for p, r in lat.items():
        if "p50" in r:
            print(f"  {p:<34}{r['p50']:>8.1f}{r['p95']:>8.1f}{r['p99']:>8.1f}{r['max']:>8.1f}  {r['errors']}")
    print(f"  (ms; achieved {lat['ALL']['achieved_rps']:.1f} req/s)")

    passed = all(c["ok"] for c in checks) and lat["ALL"]["errors"] == 0
    now = datetime.now(UTC)
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()
    out = ROOT / "artifacts" / "evidence" / f"smoke-latency-{now:%Y%m%dT%H%M%SZ}"
    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "drill": "smoke-latency",
        "label": "measured",
        "utc": now.isoformat(),
        "code_sha": sha + ("+uncommitted" if dirty else ""),
        "command": "uv run --project backend python scripts/smoke_latency.py " + " ".join(sys.argv[1:]),
        "base": a.base,
        "outcome": "passed" if passed else "failed",
        "smoke": checks,
        "latency_ms": lat,
        "limitations": [
            "single dev laptop; client, LB, APIs, DB and telemetry stack share the CPU",
            "one new TCP connection per request (no keep-alive)",
        ],
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"\n{'PASSED' if passed else 'FAILED'}  evidence: {out.relative_to(ROOT).as_posix()}/manifest.json")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
