"""Public-benchmark scorer (roadmap #5): OpenRCA-style cases (component, reason, occurrence time), strict and lenient
scoring, every number with its denominator, abstention scored separately (an abstention is never a correct answer and
never a wrong one), and an unknown prediction field never matches. Runs on the bundled SYNTHETIC sample only; it says
nothing about OpenRCA / SREGym / ITBench until those datasets are run through it."""

from __future__ import annotations

import json

from eval.public_bench import load_jsonl, score

CASES = [
    {
        "case_id": "c1",
        "answerable": True,
        "truth": {"component": "ledger-service", "reason": "pool_limit", "time": "2026-12-03T02:00:00+06:00"},
    },
    {
        "case_id": "c2",
        "answerable": True,
        "truth": {"component": "kyc-service", "reason": "crash_loop", "time": "2026-12-03T03:00:00+06:00"},
    },
    {
        "case_id": "c3",
        "answerable": True,
        "truth": {"component": "fx-rates-service", "reason": "cache_stale", "time": "2026-12-03T04:00:00+06:00"},
    },
    {"case_id": "c4", "answerable": False, "truth": None},  # evidence genuinely insufficient: abstaining is right
    {
        "case_id": "c5",
        "answerable": True,
        "truth": {"component": "payments-api", "reason": "bad_flag", "time": "2026-12-03T05:00:00+06:00"},
    },
]


def pred(case_id, component=None, reason=None, time=None, abstain=False):
    return {"case_id": case_id, "abstain": abstain, "answer": {"component": component, "reason": reason, "time": time}}


def test_strict_needs_every_field_lenient_needs_the_component():
    preds = [
        pred("c1", "ledger-service", "pool_limit", "2026-12-03T02:00:40+06:00"),  # all right (40 s inside 60 s)
        pred("c2", "kyc-service", "wrong_reason", "2026-12-03T03:00:00+06:00"),  # component only
        pred("c3", "fx-rates-service", "cache_stale", "2026-12-03T04:05:00+06:00"),  # time off by 5 min
        pred("c4", abstain=True),
        pred("c5", "ledger-service", "bad_flag", "2026-12-03T05:00:00+06:00"),  # wrong component
    ]
    r = score(CASES, preds)
    assert r["answerable"] == 4 and r["scored"] == 4
    assert r["strict"] == {"numerator": 1, "denominator": 4, "value": 0.25}
    assert r["component"] == {"numerator": 3, "denominator": 4, "value": 0.75}
    assert r["field_accuracy"]["reason"] == {"numerator": 3, "denominator": 4, "value": 0.75}
    # time matches on c1 (40 s), c2 and c5 (exact); only c3 is off (5 min). c5's wrong component does not hide it.
    assert r["field_accuracy"]["time"] == {"numerator": 3, "denominator": 4, "value": 0.75}
    assert r["correct_abstention"] == {"numerator": 1, "denominator": 1, "value": 1.0}


def test_abstaining_on_an_answerable_case_is_reported_not_counted_correct():
    preds = [pred("c1", abstain=True), pred("c2", "kyc-service", "crash_loop", "2026-12-03T03:00:00+06:00")]
    r = score(CASES[:2], preds)
    assert r["abstained_answerable"] == 1 and r["strict"]["numerator"] == 1
    assert r["strict"]["denominator"] == 2  # an abstention on an answerable case stays in the denominator
    assert r["answered"] == {"numerator": 1, "denominator": 2, "value": 0.5}
    assert r["precision_when_answered"] == {"numerator": 1, "denominator": 1, "value": 1.0}


def test_answering_when_it_should_abstain_is_a_false_answer():
    r = score([CASES[3]], [pred("c4", "ledger-service", "pool_limit", "2026-12-03T02:00:00+06:00")])
    assert r["correct_abstention"] == {"numerator": 0, "denominator": 1, "value": 0.0}
    assert r["false_answers_on_unanswerable"] == 1


def test_unknown_or_missing_prediction_fields_never_match():
    preds = [pred("c1", "ledger-service", None, None)]
    r = score(CASES[:1], preds)
    assert r["component"]["numerator"] == 1 and r["strict"]["numerator"] == 0
    assert r["field_accuracy"]["reason"]["numerator"] == 0 and r["field_accuracy"]["time"]["numerator"] == 0


def test_missing_predictions_are_listed_and_counted_as_not_answered():
    r = score(CASES[:3], [pred("c1", "ledger-service", "pool_limit", "2026-12-03T02:00:00+06:00")])
    assert r["no_prediction"] == ["c2", "c3"]
    assert r["strict"] == {"numerator": 1, "denominator": 3, "value": 0.3333}


def test_bundled_sample_loads_and_is_labelled_synthetic(tmp_path):
    from eval import public_bench

    cases = load_jsonl(public_bench.SAMPLE_CASES)
    assert len(cases) >= 5 and all(c["case_id"] for c in cases)
    r = public_bench.score_sample()
    assert r["label"].startswith("SYNTHETIC SAMPLE")
    assert r["strict"] == {"numerator": 1, "denominator": 4, "value": 0.25}  # syn-1 only; syn-3 abstained
    assert r["abstained_answerable"] == 1 and r["correct_abstention"]["numerator"] == 1
    p = tmp_path / "x.jsonl"
    p.write_text(json.dumps(cases[0]) + "\n\n", encoding="utf-8")
    assert load_jsonl(p) == [cases[0]]  # blank lines are skipped
