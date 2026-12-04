"""Steps 9-12 (domain/deliberation): model predictions are checked against measured facts, a permuted vote must be
unanimous, what the vote cites must hold, and the explanation's numbers come from code. Real fixture cases, no model."""

from __future__ import annotations

import json
import time

import pytest

from ops.domain import deliberation as dl
from ops.domain.attribution import propose
from ops.entrypoints.composition import build_case

pytestmark = pytest.mark.usefixtures("fixtures_present")


def case_of(ds: str):
    return build_case(ds, run_id=f"t-dl-{ds.replace('/', '-')}-{time.time_ns()}", source="fixture")


def alias(case, ref: str) -> str:
    return next(case.candidate_alias[c.key] for c in case.candidates if c.change_ref == ref)


def test_predictions_are_checked_against_the_case_not_believed():
    case = case_of("corrected/A")
    cause, herring = alias(case, "a41f9c2"), alias(case, "7c21e0b")
    preds = dl.check_predictions(
        case,
        {
            "predictions": [
                {
                    "candidate_id": cause,
                    "mechanism": "http1_pool_overflow",
                    "failing_service": "ledger-service",
                    "timing": "before_onset",
                },
                {
                    "candidate_id": herring,
                    "mechanism": "http1_pool_overflow",
                    "failing_service": "payments-api",
                    "timing": "ledger-service",  # a value outside the kind's closed set: dropped
                },
                {"candidate_id": cause, "mechanism": "deadline", "failing_service": "x", "timing": "after_onset"},
            ]
        },
    )
    got = [(p.candidate_id, p.kind, p.value, p.verdict) for p in preds]
    assert got == [
        (cause, "mechanism", "http1_pool_overflow", "confirmed"),
        (cause, "failing_service", "ledger-service", "confirmed"),
        (cause, "timing", "before_onset", "confirmed"),
        (herring, "mechanism", "http1_pool_overflow", "contradicted"),  # 100->200 cannot overflow the pool
        (herring, "failing_service", "payments-api", "contradicted"),
    ]  # the repeated candidate entry is dropped, not merged
    assert [p.id for p in preds] == ["P1", "P2", "P3", "P4", "P5"]
    assert dl.check_prediction(case, cause, "mechanism", "deadline")[0] == "contradicted"


def test_no_failure_signal_gives_no_data_not_a_guess():
    case = case_of("advanced/J")
    c = dl.candidate_rows(case)[0]["id"]
    assert dl.check_prediction(case, c, "mechanism", "deadline")[0] == "no_data"


def _preds(case):
    """P1-P3: the cause's predictions (all confirmed); P4: the red herring's mechanism (contradicted)."""
    return dl.check_predictions(
        case,
        {
            "predictions": [
                {
                    "candidate_id": alias(case, "a41f9c2"),
                    "mechanism": "http1_pool_overflow",
                    "failing_service": "ledger-service",
                    "timing": "before_onset",
                },
                {
                    "candidate_id": alias(case, "7c21e0b"),
                    "mechanism": "http1_pool_overflow",
                    "failing_service": "ledger-service",
                    "timing": "before_onset",
                },
            ]
        },
    )


def _vote(decision, cand, preds=(), ev=()):
    return {
        "decision": decision,
        "candidate_id": cand,
        "evidence_ids": list(ev),
        "prediction_ids": list(preds),
        "summary": "",
    }


def test_unanimous_vote_with_confirmed_predictions_is_proposed():
    case = case_of("corrected/A")
    cause, preds = alias(case, "a41f9c2"), _preds(case)
    cands = [r["id"] for r in dl.candidate_rows(case)]
    ev = [e["alias"] for e in dl.visible_evidence(case)]
    d = dl.combine_votes([_vote("propose", cause, ["P1"], ev[:2])] * 3, preds, cands, ev)
    assert (d.decision, d.candidate_id, d.prediction_ids) == ("propose", cause, ["P1"])
    assert d.agreement == "3/3 valid, unanimous"


@pytest.mark.parametrize(
    ("votes", "expect"),
    [
        ("split", "the runs disagree"),
        ("contradicted", "cited predictions do not hold"),
        ("uncited", "no confirmed prediction"),
        ("alternative_supported", "cited predictions do not hold"),
        ("one_valid", "only 1 of 3"),
    ],
)
def test_disagreement_or_unsupported_citation_becomes_request_review(votes, expect):
    case = case_of("corrected/A")
    cause, herring, preds = alias(case, "a41f9c2"), alias(case, "7c21e0b"), _preds(case)
    cands = [r["id"] for r in dl.candidate_rows(case)]
    v = {
        "split": [_vote("propose", cause, ["P1"]), _vote("propose", herring, ["P4"]), _vote("propose", cause, ["P1"])],
        "contradicted": [_vote("propose", herring, ["P4"])] * 3,
        "uncited": [_vote("propose", cause)] * 3,
        "one_valid": [_vote("propose", cause, ["P1"]), None, None],
        "alternative_supported": [_vote("propose", cause, ["P1", "P5"])] * 3,  # P5: the herring's confirmed service
    }[votes]
    d = dl.combine_votes(v, preds, cands, [])
    assert d.decision == "request_review"
    assert expect in d.reason


def test_citing_an_alternative_s_contradicted_prediction_is_counter_evidence():
    case = case_of("corrected/A")
    cause, preds = alias(case, "a41f9c2"), _preds(case)
    d = dl.combine_votes(
        [_vote("propose", cause, ["P1", "P4"])] * 3, preds, [r["id"] for r in dl.candidate_rows(case)], []
    )
    assert d.decision == "propose"  # P4: the herring's mechanism is contradicted, which rules it out


def test_unanimous_abstain_is_kept():
    case = case_of("corrected/A")
    d = dl.combine_votes([_vote("abstain", "none")] * 3, [], [r["id"] for r in dl.candidate_rows(case)], [])
    assert d.decision == "abstain"


def test_closed_shapes_reject_ids_the_model_was_not_shown_and_control_keys():
    schema = dl.proposer_schema(["C1", "C2"], ["E1"], ["P1"])
    good = dl.parse(json.dumps(_vote("propose", "C2", ["P1"], ["E1"])), schema)
    assert good.ok
    assert not dl.parse(json.dumps(_vote("propose", "C9", ["P1"])), schema).ok  # invented candidate
    assert not dl.parse(json.dumps(_vote("propose", "C2", ["P7"])), schema).ok  # invented prediction
    too_many = _vote("propose", "C2", ["P1"] * 5)
    assert "more than 4 items" in dl.parse(json.dumps(too_many), schema).reason
    sneaky = {**_vote("propose", "C2", ["P1"]), "approved": True}
    assert dl.parse(json.dumps(sneaky), schema).layer == "policy"
    assert dl.parse("{not json", schema).layer == "output"


def test_proposal_from_a_vote_still_passes_every_code_gate():
    case = case_of("corrected/A")
    cause, preds = alias(case, "a41f9c2"), _preds(case)
    cands = [r["id"] for r in dl.candidate_rows(case)]
    ev = [e["alias"] for e in dl.visible_evidence(case)]
    d = dl.combine_votes([_vote("propose", cause, ["P1"], ev[:3])] * 3, preds, cands, ev)
    p = propose(case, dl.to_attribution_step(case, d, preds), adapter="hybrid", ai=True)
    assert not p.declined and p.candidates[0]["change_ref"] == "a41f9c2"
    review = dl.combine_votes([_vote("propose", cause)] * 3, preds, cands, ev)
    q = propose(case, dl.to_attribution_step(case, review, preds), adapter="hybrid", ai=True)
    assert q.declined and q.question.startswith("Confirm before proposing")  # code admits it: ask to confirm


def test_explanation_numbers_come_only_from_slots():
    case = case_of("corrected/A")
    slots = dl.slot_values(case, alias(case, "a41f9c2"))
    kept, dropped = dl.compile_explanation(
        {
            "sentences": [
                {"text": "{target} changed {field_change} before {onset}.", "cites": ["P1"]},
                {"text": "Errors rose to 14.2% after the change.", "cites": ["E3"]},  # invented number
                {"text": "The {blast} grew.", "cites": ["E3"]},  # unknown slot
                {"text": "The pool overflowed.", "cites": ["E99"]},  # unresolvable citation
                {"text": "P1 confirms {mechanism}.", "cites": ["P1"]},  # an ID is not a number
            ]
        },
        slots,
        ["P1", "E3"],
    )
    assert [k["text"] for k in kept] == [
        f"{slots['target']} changed {slots['field_change']} before {slots['onset']}.",
        f"P1 confirms {slots['mechanism']}.",
    ]
    assert len(dropped) == 3


def test_permutations_are_distinct_and_bounded():
    assert dl.permutations(["C1", "C2", "C3"], 3) == [["C1", "C2", "C3"], ["C3", "C2", "C1"], ["C2", "C3", "C1"]]
    assert dl.permutations(["C1"], 3) == [["C1"]]


def test_local_roles_never_see_free_text():
    case = case_of("advanced/Q")  # the commit message carries an injection attempt
    shown = json.dumps(dl.visible_evidence(case, limit=40))
    for r in case.scope.evidence.records():
        if r.untrusted_text and r.signal in ("log", "change") and len(r.untrusted_text) > 20:
            assert r.untrusted_text[:40] not in shown
