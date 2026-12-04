"""The config in force at decision time rides on the cause candidate, so the plant models a cause that was already
removed while the symptom persisted (scenario M shape) instead of "fixing" it with a second revert. Asserted on the
data: the core never sees a dataset name (D20)."""

from __future__ import annotations

import copy

import pytest

from ops.adapters.fixture import datasets
from ops.application.evidence import assemble_case
from ops.entrypoints import composition
from ops.entrypoints.pipeline import candidate_fact

pytestmark = pytest.mark.usefixtures("fixtures_present")
MAX_CONN = "trafficPolicy.connectionPool.tcp.maxConnections"


def facts(ds: str) -> list[dict]:
    case = assemble_case(
        copy.deepcopy(datasets.load(ds)),
        run_id="R-cad",
        directory=composition.directory(),
        tuning=composition.tuning(),
        incident_id="INC-cad",
    )
    rows = [{"id": case.candidate_alias[c.key], "fields": [f.path for f in c.fields]} for c in case.candidates]
    return [candidate_fact(case, r, ["x"], {"routes": 1, "services": 1}) for r in rows if r["fields"]]


def test_a_revert_before_the_decision_sets_the_config_at_decision():
    cause = next(f for f in facts("advanced/M") if f["changes"][0]["commit"] == "aa31b77")
    assert [(c["field"], c["previous"], c["current"]) for c in cause["changes"]] == [(MAX_CONN, "200", "20")]
    assert cause["config_at_decision"][MAX_CONN] == "200"  # aa31b78 reverted it at 01:50, before 02:05


def test_without_a_later_change_the_config_at_decision_is_the_cause_value():
    cause = next(f for f in facts("corrected/A") if f["changes"][0]["commit"] == "a41f9c2")
    assert cause["config_at_decision"] == {c["field"]: c["current"] for c in cause["changes"]}
