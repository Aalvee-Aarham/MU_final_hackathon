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


@pytest.mark.parametrize("name,errors,total,burn,removed", [
    ("corrected/A", 4260, 30000, 142.0, {}),
    ("corrected/B", 18, 25758, 0.6988, {"canary-route": 4242}),
    ("corrected/C", 105, 21000, 5.0, {"mesh-local-rate-limit": 9000}),
    ("corrected/D", 1200, 30000, 40.0, {"retried-attempt": 2400}),
    ("corrected/E", 12, 30000, 0.4, {}),
])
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
