"""R3 blast radius + D8 severity. Expected outcomes are test data (plan.md §18), never runtime input."""

from __future__ import annotations

import pytest

from ops.adapters import config_yaml
from ops.adapters.fixture import advanced, compact
from ops.domain import blast, counters, severity, slo
from ops.domain.severity import Signal

CFG = config_yaml.load("slo")
RULES = config_yaml.exclusion_rules(CFG)
LADDER = config_yaml.ladder(CFG)
DIRECTORY = [
    {"id": s, "edge_path": e}
    for s, e in [
        ("gateway-edge", True),
        ("payments-api", True),
        ("ledger-service", True),
        ("kyc-service", True),
        ("fx-rates-service", True),
        ("fx-rates-cache", False),
    ]
]
PATH = ["gateway-edge", "payments-api", ["ledger-service", "kyc-service", "fx-rates-service"]]


def run(name: str):
    ds = compact.load(name)
    ctx = ds.doc["context"]
    g = blast.Graph.from_directory(ctx["services"], ctx["edge_path"], ctx.get("pods"))
    r = slo.evaluate(ds.requests, RULES, 0.999, ds.edge_services)
    tiers = slo.evaluate_tiers({ds.data_minutes: r.burn} if r.burn is not None else {}, ds.data_minutes, r.burn, LADDER)
    b = blast.compute(g, ds.requests, RULES, r, ds.metrics, ds.doc["log_lines"], ds.doc["trace_spans"])
    return b, severity.classify(severity.signals_from_r1(r, tiers, b, CFG))


# ---- graph -----------------------------------------------------------------------------------


def test_impact_flows_toward_edge_only():
    g = blast.Graph.from_directory(DIRECTORY, PATH)
    assert g.toward_edge("ledger-service") == ["ledger-service", "payments-api", "gateway-edge"]
    assert "kyc-service" not in g.toward_edge("ledger-service")  # siblings are never widened in
    assert g.toward_edge("payments-api") == ["payments-api", "gateway-edge"]  # never downstream


def test_off_edge_and_similar_names_are_not_impacted():
    g = blast.Graph.from_directory(DIRECTORY, PATH)
    assert g.toward_edge("fx-rates-cache") == ["fx-rates-cache"]  # off-edge: no path to the edge
    assert "fx-rates-cache" not in g.toward_edge("fx-rates-service")  # exact identity, not name similarity


def test_unknown_ids_stay_unknown():
    g = blast.Graph.from_directory(DIRECTORY, PATH)
    spans = [{"id": "S1", "status_code": "ERROR", "span_kind": "SERVER", "service": "mystery-svc", "attributes": {}}]
    r = slo.evaluate([], RULES, 0.999, frozenset({"payments-api"}))
    b = blast.compute(g, [], RULES, r, spans=spans)
    assert b["unknown"] == ["mystery-svc"] and b["services"] == []


# ---- R3 on corrected fixtures ----------------------------------------------------------------


def test_d_retry_amplification(fixtures_present):
    b, sev = run("corrected/D")
    i = b["internal"]
    assert (i["attempts"], i["failed_attempts"]) == (32400, 3600)
    assert i["attempt_error_rate"] == pytest.approx(0.1111, rel=1e-3)
    assert i["attempts_per_failed"] == 3
    assert i["load_amplification"] == pytest.approx(1.08)
    assert b["user_visible"]["budget_charged_on"] == 1200
    assert i["retry_fraction"] == pytest.approx(2400 / 32400)  # retry fraction 7.4% is not amplification 1.08×
    assert sev.level == "SEV-1" and sev.provisional


def test_e_sev2_pod_named_one_replica(fixtures_present):
    b, sev = run("corrected/E")
    assert sev.level == "SEV-2"
    assert "payments-api-7d9f8c6b5-x4k2p" in sev.reason and "ready 5 of 6" in sev.reason
    named = b["pods"]["named"]
    assert list(named) == ["payments-api-7d9f8c6b5-x4k2p"] and named["payments-api-7d9f8c6b5-x4k2p"]["metric_confirmed"]


def test_b_sev2_canary_no_page(fixtures_present):
    _, sev = run("corrected/B")
    assert sev.level == "SEV-2" and "canary 100% failing" in sev.reason


def test_c_sev2_shed(fixtures_present):
    _, sev = run("corrected/C")
    assert sev.level == "SEV-2" and "shed 30%" in sev.reason


def test_a_sev1_provisional(fixtures_present):
    _, sev = run("corrected/A")
    assert (sev.level, sev.provisional) == ("SEV-1", True)


# ---- D8 rules --------------------------------------------------------------------------------


def test_logs_alone_never_set_severity():
    g = blast.Graph.from_directory(DIRECTORY, PATH, {"payments-api": ["p1"]})
    logs = [
        {"id": f"L{i}", "level": "error", "service": "payments-api", "message": '{"pod": "p1"}'} for i in range(500)
    ]
    r = slo.evaluate([], RULES, 0.999, frozenset({"payments-api"}))
    b = blast.compute(g, [], RULES, r, logs=logs)
    sigs = severity.signals_from_r1(r, [], b, CFG)
    assert not any(s.kind == "pod" for s in sigs)
    assert severity.classify(sigs).level == "SEV-3"  # an anomaly, but no measured impact


def test_declined_cause_keeps_impact():
    s = severity.classify([Signal("edge", "availability", "page", "burn 40×")], cause_declined=True)
    assert (s.level, s.impact) == ("UNATTRIBUTED", "SEV-1")


def test_severity_changed_event_only_on_change():
    a = severity.classify([Signal("subset", "canary", "degraded", "x")])
    b = severity.classify([Signal("edge", "availability", "page", "y")])
    assert severity.severity_changed(a, a) is None
    assert severity.severity_changed(a, b)["to"] == "SEV-1"


def test_n_is_sev2_latency_only(fixtures_present):
    r = counters.evaluate_72h(advanced.load("advanced/N").series, CFG, LADDER)
    sigs = severity.signals_from_counters(r)
    assert severity.classify(sigs).level == "SEV-2"
    assert any(s.kind == "latency" for s in sigs) and not any(s.kind == "availability" for s in sigs)
