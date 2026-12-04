"""The local labels are well-formed and every labelled ref names a real change in that dataset's fixture.

This checks the labels against the fixtures (no typos, no invented commits); it does not check the labels against
the organizers' truth, which is not available. Local evaluation, not official.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from ops.adapters.fixture import datasets
from ops.application.calibration import ABSTAIN, CAUSE, CAUSE_OR_ABSTAIN, NO_CONFIG_CAUSE, UNLABELLED
from ops.entrypoints import composition

LABELS = yaml.safe_load((Path(__file__).parent / "labels.yaml").read_text(encoding="utf-8"))
KINDS = {CAUSE, CAUSE_OR_ABSTAIN, ABSTAIN, NO_CONFIG_CAUSE, UNLABELLED}


def test_every_dataset_has_exactly_one_label_of_a_known_kind():
    assert set(LABELS["cases"]) == set(datasets.available())
    for ds, lb in LABELS["cases"].items():
        assert lb["kind"] in KINDS, ds
        assert bool(lb.get("refs")) == (lb["kind"] in {CAUSE, CAUSE_OR_ABSTAIN}), ds
        assert lb.get("basis"), ds


@pytest.mark.usefixtures("fixtures_present")
@pytest.mark.parametrize("ds", sorted(d for d, lb in LABELS["cases"].items() if lb.get("refs") or lb.get("ruled_out")))
def test_labelled_refs_exist_as_change_candidates_in_the_fixture(ds):
    case = composition.build_case(ds, "R-labels", "INC-labels", source="fixture")
    refs = {c.change_ref for c in case.candidates}
    lb = LABELS["cases"][ds]
    assert set(lb.get("refs") or ()) <= refs, (ds, sorted(refs))
    assert set(lb.get("ruled_out") or ()) <= refs, (ds, sorted(refs))
