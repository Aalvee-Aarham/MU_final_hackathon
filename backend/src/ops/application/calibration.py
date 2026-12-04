"""Calibration (plan §10.4, R14): score attribution outcomes against an explicit, locally labelled set.

Pure arithmetic with stdlib only. The labels are passed in by the caller (the evaluation runner under tests/eval);
src/ never opens the labels file. Every metric carries its numerator, denominator and failing cases; a metric with
no evaluable case is `None` (unknown), never 0. The report is always labelled as a local evaluation.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

LABEL = "local evaluation, not official"

CAUSE = "cause"
CAUSE_OR_ABSTAIN = "cause_or_abstain"
ABSTAIN = "abstain"
NO_CONFIG_CAUSE = "no_config_cause"
UNLABELLED = "unlabelled"
_ABSTAIN_IS_RIGHT = {ABSTAIN, NO_CONFIG_CAUSE}


@dataclass(frozen=True)
class Outcome:
    """What one attribution run produced for one dataset (taken from its AttributionRun / evidence manifest)."""

    dataset: str
    declined: bool
    top_ref: str | None  # the system's top proposal (None when declined)
    model_top_ref: str | None  # the model's own first pick before code checks; None if rejected or not ranked
    model_attempted: bool  # a model was called for this case (False for rules-only runs)
    adapter: str
    ai: bool
    mechanism: str | None = None
    paths: tuple[tuple[str, bool, bool], ...] = ()  # (evidence alias, resolvable in this run, supports the claim)
    error: str | None = None


def _metric(num: int, den: int, failures: Iterable[str] = ()) -> dict[str, Any]:
    return {
        "numerator": num,
        "denominator": den,
        "value": round(num / den, 4) if den else None,
        "failures": sorted(failures),
    }


def _cause_matches(o: Outcome, label: Mapping[str, Any]) -> bool:
    if o.declined or o.top_ref is None or o.top_ref not in set(label.get("refs") or ()):
        return False
    want = label.get("mechanism")
    return want is None or o.mechanism == want


def _correct(o: Outcome, label: Mapping[str, Any]) -> bool:
    if o.error:
        return False
    kind = label["kind"]
    if kind == CAUSE:
        return _cause_matches(o, label)
    if kind == CAUSE_OR_ABSTAIN:
        return o.declined or _cause_matches(o, label)
    if kind in _ABSTAIN_IS_RIGHT:
        return o.declined
    raise ValueError(f"unknown label kind {kind!r}")


def score(outcomes: Sequence[Outcome], labels: Mapping[str, Any]) -> dict[str, Any]:
    cases: Mapping[str, Mapping[str, Any]] = labels["cases"]
    ran = {o.dataset for o in outcomes}
    labelled: list[tuple[Outcome, Mapping[str, Any]]] = []
    unlabelled: list[str] = []
    for o in outcomes:
        label = cases.get(o.dataset)
        if label is None or label.get("kind") == UNLABELLED:
            unlabelled.append(o.dataset)
        else:
            labelled.append((o, label))

    acc_ok = [o.dataset for o, lb in labelled if _correct(o, lb)]
    acc_bad = [o.dataset for o, lb in labelled if not _correct(o, lb)]

    proposals = [(o, lb) for o, lb in labelled if not o.error and not o.declined and o.top_ref is not None]
    prec_bad = [
        o.dataset for o, lb in proposals if not (lb["kind"] in (CAUSE, CAUSE_OR_ABSTAIN) and _cause_matches(o, lb))
    ]

    should_abstain = [(o, lb) for o, lb in labelled if lb["kind"] in _ABSTAIN_IS_RIGHT]
    abst_bad = [o.dataset for o, _ in should_abstain if o.error or not o.declined]

    answerable = [(o, lb) for o, lb in labelled if lb["kind"] == CAUSE and not o.error]
    false_abst = [o.dataset for o, _ in answerable if o.declined]

    paths = [(o.dataset, p) for o, _ in labelled if not o.error for p in o.paths]
    path_bad = [f"{ds}:{p[0]}" for ds, p in paths if not (p[1] and p[2])]

    model_cases = [(o, lb) for o, lb in labelled if lb["kind"] == CAUSE and o.model_attempted and not o.error]
    model_bad = [o.dataset for o, lb in model_cases if o.model_top_ref not in set(lb.get("refs") or ())]

    return {
        "label": LABEL,
        "labelled": len(labelled),
        "unlabelled": sorted(unlabelled),
        "not_run": sorted(ds for ds, lb in cases.items() if lb.get("kind") != UNLABELLED and ds not in ran),
        "errors": [{"dataset": o.dataset, "error": o.error} for o in outcomes if o.error],
        "metrics": {
            "case_accuracy": _metric(len(acc_ok), len(labelled), acc_bad),
            "attribution_precision": _metric(len(proposals) - len(prec_bad), len(proposals), prec_bad),
            "correct_abstention_rate": _metric(len(should_abstain) - len(abst_bad), len(should_abstain), abst_bad),
            "false_abstention_rate": _metric(len(false_abst), len(answerable), false_abst),
            "evidence_path_validity": _metric(len(paths) - len(path_bad), len(paths), path_bad),
            "model_top1": _metric(len(model_cases) - len(model_bad), len(model_cases), model_bad),
        },
    }
