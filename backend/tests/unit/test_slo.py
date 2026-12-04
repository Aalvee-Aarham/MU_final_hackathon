"""R1 on the corrected fixtures (oracle: plan.md §18). Expected numbers are test data, never runtime input."""

from __future__ import annotations

import pytest

from ops.adapters import config_yaml
from ops.adapters.fixture import compact
from ops.domain import slo

CFG = config_yaml.load("slo")
RULES = config_yaml.exclusion_rules(CFG)
LADDER = config_yaml.ladder(CFG)


def run(name: str, objective: float = 0.999):
    ds = compact.load(name)
    r = slo.evaluate(ds.requests, RULES, objective, ds.edge_services)
    return ds, r, {x.id: x for x in r.rules}


@pytest.mark.parametrize(
    "name,errors,total,burn,removed",
    [
        ("corrected/A", 4260, 30000, 142.0, {}),
        ("corrected/B", 18, 25758, 0.6988, {"canary-route": 4242}),
        ("corrected/C", 105, 21000, 5.0, {"mesh-local-rate-limit": 9000}),
        ("corrected/D", 1200, 30000, 40.0, {"retried-attempt": 2400}),
        ("corrected/E", 12, 30000, 0.4, {}),
    ],
)
def test_corrected_sli(fixtures_present, name, errors, total, burn, removed):
    _, r, rules = run(name)
    assert (r.eligible_errors, r.eligible) == (errors, total)
    assert r.burn == pytest.approx(burn, rel=1e-3)
    for rule_id, n in removed.items():
        assert rules[rule_id].removed == n


def test_counterfactual_without_canary_is_the_raw_rate(fixtures_present):
    _, r, rules = run("corrected/B")
    assert rules["canary-route"].error_rate_without == pytest.approx(4260 / 30000)
    assert r.canary_failure_rate == 1.0


def test_objective_change_recomputes(fixtures_present):
    _, r, _ = run("corrected/A", objective=0.99)
    assert r.burn == pytest.approx(14.2)


def test_d7_tiers_for_a_short_fixture(fixtures_present):
    ds, r, _ = run("corrected/A")
    tiers = slo.evaluate_tiers({ds.data_minutes: r.burn}, ds.data_minutes, r.burn, LADDER)
    t1 = tiers[0]
    assert (t1.state, t1.decision) == ("INSUFFICIENT_DATA", "provisional_page")
    assert t1.projected_clean_prior == pytest.approx(11.833, rel=1e-3)  # erratum 5
    assert t1.burn_minutes_to_page == pytest.approx(6.08, rel=1e-2)


def test_d7_tiers_for_c_watch_lower_tiers_only(fixtures_present):
    ds, r, _ = run("corrected/C")
    decisions = [t.decision for t in slo.evaluate_tiers({ds.data_minutes: r.burn}, ds.data_minutes, r.burn, LADDER)]
    assert decisions == ["none", "none", "watch", "watch"]


def test_budget_matches_appendix_c():
    b = slo.budget(4260, 0.999, 100 * 30 * 86400, 30, estimated=True)
    assert b.allowed == pytest.approx(259_200)
    assert b.consumed_fraction == pytest.approx(0.016435, rel=1e-3)


def test_zero_denominator_is_unknown_not_healthy():
    r = slo.evaluate([], RULES, 0.999, frozenset({"payments-api"}))
    assert (r.error_rate, r.sli, r.burn) == (None, None, None)


def test_bad_objective_rejected():
    with pytest.raises(ValueError):
        slo.evaluate([], RULES, 1.0, frozenset())


# ---- metric-series path -----------------------------------------------------------------------


def run_metrics(name: str, objective: float = 0.999):
    ds = compact.load(name)
    svc = CFG["services"]["payments-api"]
    m = slo.evaluate_metrics(
        ds.metrics,
        RULES,
        objective,
        ds.edge_services,
        svc["measured_at"],
        CFG["sli_metrics"]["total"],
        CFG["sli_metrics"]["errors"],
    )
    return ds, m


@pytest.mark.parametrize(
    "name,errors,total,burn",
    [
        ("corrected/A", 4260, 30000, 142.0),
        ("corrected/B", 18, 25758, 0.6988),
        ("corrected/C", 105, 21000, 5.0),
        ("corrected/D", 1200, 30000, 40.0),
        ("corrected/E", 12, 30000, 0.4),
    ],
)
def test_metric_path_matches_request_path(fixtures_present, name, errors, total, burn):
    _, m = run_metrics(name)
    assert (m.eligible_errors, m.eligible) == (errors, total)
    assert m.burn == pytest.approx(burn, rel=1e-3)
    _, r, _ = run(name)
    assert slo.compare_paths(r, m) is None


def test_metric_path_does_not_double_count_aggregate_and_split(fixtures_present):
    _, m = run_metrics("corrected/B")  # aggregate 30,000 plus stable/canary split 25,758 + 4,242
    assert m.population == 30000
    canary = next(x for x in m.rules if x.id == "canary-route")
    assert (canary.applied, canary.removed_total, canary.removed_errors) == (True, 4242, 4242)
    assert m.gaps == ()


def test_status_split_removes_shed_requests(fixtures_present):
    _, m = run_metrics("corrected/C")  # totals not split by status: 429 errors are whole requests
    shed = next(x for x in m.rules if x.id == "mesh-local-rate-limit")
    assert (shed.removed_total, shed.derived_from_errors) == (9000, True)


def test_rule_without_metric_labels_is_reported_not_applied(fixtures_present):
    _, m = run_metrics("corrected/D")
    retry = next(x for x in m.rules if x.id == "retried-attempt")
    assert not retry.applied


def _s(i, name, value, **labels):
    return slo.MetricSample(i, name, {"service": "api", "source": "edge", **labels}, value)


def test_disagreement_is_a_gap_never_an_average():
    req = slo.evaluate(
        [slo.Request(0, "/", "api", "error", 1, False, False)] * 2
        + [slo.Request(0, "/", "api", "success", 1, False, False)] * 8,
        [],
        0.99,
        frozenset({"api"}),
    )
    met = slo.evaluate_metrics([_s("T", "t", 10), _s("E", "e", 5)], [], 0.99, frozenset({"api"}), "edge", "t", "e")
    gap = slo.compare_paths(req, met)
    assert gap["kind"] == "sli_path_disagreement"
    assert (gap["request"]["error_rate"], gap["metric"]["error_rate"]) == (0.2, 0.5)


def test_split_mismatch_and_no_data_are_gaps():
    met = slo.evaluate_metrics(
        [_s("T", "t", 10), _s("T1", "t", 4, rollout="a"), _s("E", "e", None)],
        [],
        0.99,
        frozenset({"api"}),
        "edge",
        "t",
        "e",
    )
    kinds = {g["kind"] for g in met.gaps}
    assert kinds == {"split_mismatch", "no_data"}
    assert met.population == 10


def test_no_series_is_unknown_not_healthy():
    met = slo.evaluate_metrics([], [], 0.99, frozenset({"api"}), "edge", "t", "e")
    assert (met.error_rate, met.burn) == (None, None)


def test_legacy_b_watches_but_never_pages(fixtures_present):
    ds, r, _ = run("B")
    assert ds.reading == "legacy"
    assert (r.eligible_errors, r.eligible) == (181, 25920)
    assert r.burn == pytest.approx(6.98, rel=1e-2)
    decisions = [t.decision for t in slo.evaluate_tiers({ds.data_minutes: r.burn}, ds.data_minutes, r.burn, LADDER)]
    assert "page" not in decisions and "provisional_page" not in decisions
    assert "watch" in decisions
