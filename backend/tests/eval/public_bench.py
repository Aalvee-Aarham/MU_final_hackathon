"""Public-benchmark scorer (roadmap #5), OpenRCA style: each case asks for a root-cause component, reason and
occurrence time. Cases and predictions are JSONL so any benchmark (OpenRCA, SREGym, ITBench) can be converted once and
scored here, offline, with the same rules every time.

  case:        {"case_id", "answerable": bool, "truth": {"component", "reason", "time"} | null}
  prediction:  {"case_id", "abstain": bool, "answer": {"component", "reason", "time"}}

Rules (strict on purpose): strict = component AND reason AND time all correct (time within TIME_TOLERANCE_S);
an unknown (None) field never matches; an abstention is never a correct answer and never a wrong one: on an answerable
case it stays in every denominator, on an unanswerable case it is the correct outcome; a case with no prediction is
listed and counts as not answered. Every figure carries numerator/denominator. LOCAL SCORER: it reports nothing about a
public benchmark until that benchmark's cases and this agent's predictions are run through it.

  uv run python tests/eval/public_bench.py --cases cases.jsonl --predictions preds.jsonl [--out report.json]
  (no arguments: the bundled SYNTHETIC SAMPLE)"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

TIME_TOLERANCE_S = 60
HERE = Path(__file__).parent
SAMPLE_CASES = HERE / "public_bench_sample" / "cases.jsonl"
SAMPLE_PREDICTIONS = HERE / "public_bench_sample" / "predictions.jsonl"
FIELDS = ("component", "reason", "time")


def load_jsonl(path: Path | str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def _ratio(n: int, d: int) -> dict[str, Any]:
    return {"numerator": n, "denominator": d, "value": round(n / d, 4) if d else None}


def _same_time(a: Any, b: Any) -> bool:
    try:
        return (
            abs((datetime.fromisoformat(str(a)) - datetime.fromisoformat(str(b))).total_seconds()) <= TIME_TOLERANCE_S
        )
    except (TypeError, ValueError):
        return False


def _field_ok(field: str, truth: Any, given: Any) -> bool:
    if truth is None or given is None:
        return False  # unknown never matches
    return _same_time(truth, given) if field == "time" else str(truth).strip().lower() == str(given).strip().lower()


def score(cases: list[dict[str, Any]], predictions: list[dict[str, Any]], label: str | None = None) -> dict[str, Any]:
    by_id = {p["case_id"]: p for p in predictions}
    answerable = [c for c in cases if c.get("answerable", True)]
    unanswerable = [c for c in cases if not c.get("answerable", True)]
    ok = {f: 0 for f in FIELDS}
    strict = answered = abstained_answerable = 0
    for c in answerable:
        p = by_id.get(c["case_id"])
        if p is None or p.get("abstain"):
            abstained_answerable += bool(p and p.get("abstain"))
            continue
        answered += 1
        hits = {f: _field_ok(f, c["truth"].get(f), (p.get("answer") or {}).get(f)) for f in FIELDS}
        for f in FIELDS:
            ok[f] += hits[f]
        strict += all(hits.values())
    right_abstain = false_answers = 0
    for c in unanswerable:
        p = by_id.get(c["case_id"])
        if p is not None and p.get("abstain"):
            right_abstain += 1
        elif p is not None:
            false_answers += 1
    n = len(answerable)
    return {
        "label": label or "local scorer",
        "answerable": n,
        "unanswerable": len(unanswerable),
        "scored": n,
        "strict": _ratio(strict, n),
        "component": _ratio(ok["component"], n),
        "field_accuracy": {f: _ratio(ok[f], n) for f in FIELDS},
        "answered": _ratio(answered, n),
        "precision_when_answered": _ratio(strict, answered),
        "abstained_answerable": abstained_answerable,
        "correct_abstention": _ratio(right_abstain, len(unanswerable)),
        "false_answers_on_unanswerable": false_answers,
        "no_prediction": [c["case_id"] for c in cases if c["case_id"] not in by_id],
        "time_tolerance_s": TIME_TOLERANCE_S,
    }


def score_sample() -> dict[str, Any]:
    return score(
        load_jsonl(SAMPLE_CASES),
        load_jsonl(SAMPLE_PREDICTIONS),
        label="SYNTHETIC SAMPLE (hand-written to exercise the scorer; not a benchmark result)",
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cases")
    ap.add_argument("--predictions")
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    if bool(args.cases) != bool(args.predictions):
        ap.error("give both --cases and --predictions, or neither (bundled synthetic sample)")
    if args.cases:
        report = score(load_jsonl(args.cases), load_jsonl(args.predictions), label=f"scored from {args.cases}")
    else:
        report = score_sample()
    text = json.dumps(report, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
