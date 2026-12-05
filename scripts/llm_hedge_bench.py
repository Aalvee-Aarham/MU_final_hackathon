"""A/B: LLM step latency with and without hedging across the key pool (primary provider only, real calls).

    uv run --project backend python scripts/llm_hedge_bench.py --rounds 15 --hedges 1,3

Same prompt as `cli llm-smoke` (corrected-A evidence, attributor role). Arms are interleaved round by round so both see
the same provider conditions. Every answer goes through the real output validator. Writes
artifacts/evidence/llm-hedge-bench-<ts>/manifest.json. Keys are never printed or written.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import re
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from ops.adapters.fixture import compact
from ops.adapters.fixture.evidence import partone_scope
from ops.adapters.reasoning import ReasoningUnavailable
from ops.adapters.reasoning.llm import LlmReasoning, LlmSettings
from ops.adapters.settings import load_dotenv
from ops.domain.guardrails import Rejection, validate_step
from ops.entrypoints import composition
from ops.entrypoints.cli import _smoke_context


def pct(xs: list[float]) -> dict:
    if len(xs) < 2:
        return {"n": len(xs)}
    q = statistics.quantiles(xs, n=100, method="inclusive")
    return {"n": len(xs), "p50": q[49], "p95": q[94], "max": max(xs), "mean": statistics.fmean(xs)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=15)
    ap.add_argument("--hedges", default="1,3")
    a = ap.parse_args()
    load_dotenv()
    base = LlmSettings.from_env()
    hedges = [int(h) for h in a.hedges.split(",")]
    arms = {h: LlmReasoning(dataclasses.replace(base, hedge=h), retries=0) for h in hedges}
    rows: list[dict] = []
    print(f"{base.model} @ {base.base_url.split('/')[2]}, {len(base.keys)} keys, {a.rounds} rounds, hedges {hedges}")
    for r in range(a.rounds):
        for h in hedges if r % 2 == 0 else hedges[::-1]:  # alternate order so neither arm always goes first
            scope = partone_scope(compact.load("corrected/A"), run_id=f"bench-{r}-{h}")
            ctx = _smoke_context(scope)
            t = time.perf_counter()
            try:
                raw = arms[h].step(ctx)
                ms = (time.perf_counter() - t) * 1000
                ledger = composition.budget_ledger()
                ledger.reserve_step(time.monotonic())
                out = validate_step(
                    raw, scope, composition.guardrail_policy(), ledger, now=time.monotonic(), role="attributor"
                )
                ok, err = not isinstance(out, Rejection), None
            except ReasoningUnavailable as exc:
                # provider errors can carry the account's organization id: never written to evidence
                ms, ok, err = (time.perf_counter() - t) * 1000, False, re.sub(r"org_\w+", "org_***", str(exc))[:160]
            meta = arms[h].last_meta if err is None else arms[h].last_attempt
            rows.append(
                {
                    "round": r,
                    "hedge": h,
                    "ms": round(ms),
                    "valid": ok,
                    "http_calls": meta.get("http_calls", meta.get("calls")),
                    "error": err,
                }
            )
            print(
                f"  round {r:>2} hedge {h}: {ms:7.0f} ms  calls={rows[-1]['http_calls']}  {'valid' if ok else err or 'REJECTED'}"
            )
    summary = {}
    for h in hedges:
        mine = [x for x in rows if x["hedge"] == h]
        summary[h] = {
            **pct([x["ms"] for x in mine if x["valid"]]),
            "valid": sum(x["valid"] for x in mine),
            "failed": sum(not x["valid"] for x in mine),
            "http_calls_mean": statistics.fmean(x["http_calls"] or 0 for x in mine),
        }
    print(f"\n  {'hedge':<6}{'p50':>8}{'p95':>8}{'max':>8}{'mean':>8}  valid/failed  http calls/step")
    for h, s in summary.items():
        if "p50" in s:
            print(
                f"  {h:<6}{s['p50']:>8.0f}{s['p95']:>8.0f}{s['max']:>8.0f}{s['mean']:>8.0f}  {s['valid']}/{s['failed']}  {s['http_calls_mean']:.1f}"
            )
    now = datetime.now(UTC)
    out = ROOT / "artifacts" / "evidence" / f"llm-hedge-bench-{now:%Y%m%dT%H%M%SZ}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "manifest.json").write_text(
        json.dumps(
            {
                "drill": "llm-hedge-bench",
                "label": "measured (real provider calls)",
                "utc": now.isoformat(),
                "model": base.model,
                "provider_host": base.base_url.split("/")[2],
                "keys": len(base.keys),
                "summary_ms": summary,
                "rows": rows,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nevidence: {out.relative_to(ROOT).as_posix()}/manifest.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
