"""Local evaluation runner (R14, plan §10.4): run attribution on every labelled dataset and score it with
ops.application.calibration.score. LOCAL EVALUATION, NOT OFFICIAL.

  rules (no model):      uv run python tests/eval/run_eval.py --adapter rules
  real model, R15 loop:  uv run python tests/eval/run_eval.py --adapter llm --loop
  from recorded runs:    uv run python tests/eval/run_eval.py --from-manifests <dir-glob>

Writes artifacts/evidence/eval-<adapter>-<UTC>/report.json with per-case outcomes and every metric's denominator."""

from __future__ import annotations

import argparse
import glob
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import yaml

from ops.adapters.fixture import datasets
from ops.adapters.paths import REPO_ROOT
from ops.application.calibration import Outcome, score
from ops.entrypoints import composition

LABELS = yaml.safe_load((Path(__file__).parent / "labels.yaml").read_text(encoding="utf-8"))


def _model_first_pick(proposal: dict, trajectory: list[dict], raw_outputs: list[dict]) -> str | None:
    """The model's own first-ranked candidate before code checks: the last parsed attributor output with a ranking,
    only when a real model's attributor step was accepted by the validator. Aliases map back via the proposal."""
    if not any(t.get("role") in (None, "attributor") and t.get("ai") and t.get("accepted") for t in trajectory):
        return None
    alias_to_ref = {
        r.get("id"): r.get("change_ref")
        for r in [*(proposal.get("candidates") or []), *(proposal.get("ruled_out") or [])]
    }
    first = None
    for r in raw_outputs:
        try:
            j = json.loads(r.get("text") or "")
        except (TypeError, ValueError):
            continue
        if isinstance(j, dict) and j.get("ranking"):
            first = j["ranking"][0].get("candidate_id")
    return alias_to_ref.get(first) if first else None


def _vote_pick(deliberation: dict | None, case) -> str | None:
    """Steps 9-12 path: the model's own pick is the first valid attribution vote (candidates in analyzer order),
    before the unanimity and citation checks; None when no vote proposed a candidate."""
    votes = [v for v in ((deliberation or {}).get("decision") or {}).get("votes") or [] if v]
    picks = [v.get("candidate_id") for v in votes if v.get("decision") == "propose"]
    c = case.by_alias(picks[0]) if picks and case is not None else None
    return c.change_ref if c is not None else None


def outcome_from(
    dataset: str,
    proposal: dict,
    trajectory: list[dict],
    raw_outputs: list[dict],
    case,
    deliberation: dict | None = None,
) -> Outcome:
    top = (proposal.get("candidates") or [{}])[0] if not proposal.get("declined") else {}
    model_attempted = any(t.get("ai") for t in trajectory)
    paths = []
    for a in top.get("supporting") or []:
        rec = case.scope.evidence.resolve(a) if case is not None else None
        paths.append((a, rec is not None, rec is not None))
    return Outcome(
        dataset=dataset,
        declined=bool(proposal.get("declined")),
        top_ref=top.get("change_ref"),
        model_top_ref=(
            _vote_pick(deliberation, case)
            if deliberation is not None
            else _model_first_pick(proposal, trajectory, raw_outputs)
        ),
        model_attempted=model_attempted,
        adapter=str(proposal.get("adapter")),
        ai=bool(proposal.get("ai")),
        mechanism=top.get("mechanism"),
        paths=tuple(paths),
    )


def run_live(adapter: str, loop: bool) -> list[Outcome]:
    from ops.application.agent import attribute
    from ops.application.investigate import investigate

    out = []
    for ds in datasets.available():
        try:
            case = composition.build_case(ds, f"R-eval-{time.time_ns()}", "INC-eval", source="fixture")
            model = composition.reasoning_adapter(adapter)
            fb = composition.reasoning_adapter("rules") if adapter != "rules" else None
            fn = investigate if loop else attribute
            run = fn(
                case,
                model,
                policy=composition.guardrail_policy(),
                budget=composition.budget_ledger(),
                fallback=fb,
                max_attempts=composition.max_attempts(),
            )
            out.append(
                outcome_from(ds, run.proposal.to_dict(), run.trajectory, run.raw_outputs, case, run.deliberation)
            )
        except Exception as exc:  # noqa: BLE001 - an error is a failed case, listed, never dropped
            out.append(
                Outcome(
                    dataset=ds,
                    declined=False,
                    top_ref=None,
                    model_top_ref=None,
                    model_attempted=False,
                    adapter=adapter,
                    ai=False,
                    error=f"{type(exc).__name__}: {str(exc)[:200]}",
                )
            )
        print(f"{ds}: {out[-1].top_ref or ('declined' if out[-1].declined else out[-1].error)}", file=sys.stderr)
    return out


def run_manifests(pattern: str) -> list[Outcome]:
    """Score recorded runs (latest manifest per dataset). Evidence aliases are checked against a rebuilt case: the
    fixture source assigns aliases deterministically, so the same alias names the same record."""
    latest: dict[str, Path] = {}
    for p in sorted(glob.glob(pattern)):
        doc = json.loads(Path(p).read_text(encoding="utf-8"))
        latest[doc["dataset"]] = Path(p)
    out = []
    for ds, p in sorted(latest.items()):
        doc = json.loads(p.read_text(encoding="utf-8"))
        case = composition.build_case(ds, f"R-eval-{time.time_ns()}", "INC-eval", source="fixture")
        out.append(
            outcome_from(
                ds,
                doc["proposal"],
                doc.get("trajectory") or [],
                doc.get("raw_outputs") or [],
                case,
                doc.get("deliberation"),
            )
        )
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", choices=["rules", "llm", "laya_smol", "laya_qwen"], default="rules")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--from-manifests")
    a = ap.parse_args()
    outcomes = run_manifests(a.from_manifests) if a.from_manifests else run_live(a.adapter, a.loop)
    report = score(outcomes, LABELS)
    report["adapter"] = (
        f"recorded manifests: {a.from_manifests}" if a.from_manifests else a.adapter + (" (R15 loop)" if a.loop else "")
    )
    report["cases"] = [{**o.__dict__, "paths": len(o.paths)} for o in outcomes]
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    name = "manifests" if a.from_manifests else a.adapter + ("-loop" if a.loop else "")
    d = REPO_ROOT / "artifacts" / "evidence" / f"eval-{name}-{stamp}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "report.json").write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    m = report["metrics"]
    for k, v in m.items():
        print(f"{k}: {v['numerator']}/{v['denominator']} = {v['value']}  failures={v['failures']}")
    print(
        f"labelled={report['labelled']} unlabelled={report['unlabelled']} not_run={report['not_run']} "
        f"errors={len(report['errors'])}  label: {report['label']}"
    )
    print(f"report: {d.relative_to(REPO_ROOT)}/report.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
