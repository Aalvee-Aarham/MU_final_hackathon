"""Calibration scoring (plan §10.4, R14): pure arithmetic over run outcomes and local labels, with denominators."""

from __future__ import annotations

from ops.application.calibration import LABEL, Outcome, score

LABELS = {
    "cases": {
        "a": {"kind": "cause", "refs": ["c1"]},
        "b": {"kind": "cause", "refs": ["c2"], "mechanism": "http2_stream_limit"},
        "p": {"kind": "abstain"},
        "l": {"kind": "no_config_cause"},
        "s": {"kind": "cause_or_abstain", "refs": ["c9"]},
        "d": {"kind": "unlabelled"},
    }
}


def out(ds, *, top=None, declined=False, model_top=None, attempted=True, mech=None, paths=()):
    return Outcome(
        dataset=ds,
        declined=declined,
        top_ref=None if declined else top,
        model_top_ref=model_top,
        model_attempted=attempted,
        adapter="llm",
        ai=attempted,
        mechanism=mech,
        paths=tuple(paths),
    )


def m(report, name):
    r = report["metrics"][name]
    return r["numerator"], r["denominator"], r["value"]


def test_perfect_run_scores_one_with_exact_denominators_and_the_local_label():
    rep = score(
        [
            out("a", top="c1", model_top="c1", paths=[("E1", True, True)]),
            out("b", top="c2", mech="http2_stream_limit", model_top="c2"),
            out("p", declined=True),
            out("l", declined=True),
            out("s", declined=True),
            out("d", top="x"),
        ],
        LABELS,
    )
    assert rep["label"] == LABEL == "local evaluation, not official"
    assert m(rep, "case_accuracy") == (5, 5, 1.0)
    assert m(rep, "attribution_precision") == (2, 2, 1.0)
    assert m(rep, "correct_abstention_rate") == (2, 2, 1.0)
    assert m(rep, "false_abstention_rate") == (0, 2, 0.0)
    assert m(rep, "evidence_path_validity") == (1, 1, 1.0)
    assert m(rep, "model_top1") == (2, 2, 1.0)
    assert rep["unlabelled"] == ["d"] and rep["labelled"] == 5


def test_declining_an_answerable_case_is_a_miss_not_a_wrong_claim():
    rep = score([out("a", declined=True)], LABELS)
    assert m(rep, "case_accuracy") == (0, 1, 0.0)
    assert m(rep, "false_abstention_rate") == (1, 1, 1.0)
    assert m(rep, "attribution_precision") == (0, 0, None)  # no proposal made: unknown, never 0
    assert rep["metrics"]["case_accuracy"]["failures"] == ["a"]


def test_proposing_a_cause_where_none_exists_is_wrong_twice():
    rep = score([out("l", top="c7"), out("p", top="c8")], LABELS)
    assert m(rep, "attribution_precision") == (0, 2, 0.0)
    assert m(rep, "correct_abstention_rate") == (0, 2, 0.0)


def test_cause_or_abstain_accepts_either_but_not_a_wrong_cause():
    assert m(score([out("s", top="c9")], LABELS), "case_accuracy") == (1, 1, 1.0)
    assert m(score([out("s", declined=True)], LABELS), "case_accuracy") == (1, 1, 1.0)
    assert m(score([out("s", top="c1")], LABELS), "case_accuracy") == (0, 1, 0.0)


def test_a_labelled_mechanism_must_match():
    rep = score([out("b", top="c2", mech="http1_pool_overflow")], LABELS)
    assert m(rep, "case_accuracy") == (0, 1, 0.0)


def test_model_top1_counts_a_rejected_model_output_as_a_miss_and_skips_non_ai_runs():
    rep = score(
        [
            out("a", top="c1", model_top=None, attempted=True),  # model output rejected; analyzer answered
            out("b", top="c2", mech="http2_stream_limit", model_top="c2"),
            out("s", top="c9", attempted=False),
        ],
        LABELS,
    )  # rules run: no model to score
    assert m(rep, "model_top1") == (1, 2, 0.5)
    assert m(rep, "case_accuracy") == (3, 3, 1.0)  # the system answer is scored separately from the model's pick


def test_invalid_evidence_paths_are_counted_per_path():
    rep = score([out("a", top="c1", paths=[("E1", True, True), ("E2", True, False), ("E9", False, False)])], LABELS)
    assert m(rep, "evidence_path_validity") == (1, 3, round(1 / 3, 4))


def test_labelled_cases_that_did_not_run_are_listed_not_dropped():
    rep = score([out("a", top="c1")], LABELS)
    assert set(rep["not_run"]) == {"b", "p", "l", "s"}
    err = score(
        [
            Outcome(
                dataset="a",
                declined=False,
                top_ref=None,
                model_top_ref=None,
                model_attempted=False,
                adapter="llm",
                ai=False,
                error="boom",
            )
        ],
        LABELS,
    )
    assert err["errors"] == [{"dataset": "a", "error": "boom"}] and m(err, "case_accuracy") == (0, 1, 0.0)
