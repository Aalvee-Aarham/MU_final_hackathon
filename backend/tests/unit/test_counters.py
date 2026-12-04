"""R8 72 h evaluator. Expected outcomes are test data (plan.md §18), never runtime input."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from ops.adapters import config_yaml
from ops.adapters.fixture import advanced
from ops.domain import counters
from ops.domain.counters import Series

CFG = config_yaml.load("slo")
LADDER = config_yaml.ladder(CFG)


def run(name: str, cfg=CFG):
    return counters.evaluate_72h(advanced.load(name).series, cfg, LADDER)


def decisions(r) -> list[str]:
    return [t["decision"] for t in (r or {}).get("tiers", [])]


# ---- increments -------------------------------------------------------------------------------


def test_reset_uses_new_value_not_negative_delta():
    assert counters.increments(Series("c", {}, [10, 15, 3, 7])) == [None, 5, 3, 4]


def test_gap_is_unknown_and_spanning_increment_carries_forward():
    inc = counters.increments(Series("c", {}, [10, None, None, 16, 18]))
    assert inc == [None, None, None, 6, 2]  # never zero, never spread over the gap
    assert counters.gaps(Series("c", {}, [10, None, None, 16])) == [{"from_point": 1, "to_point": 2, "minutes": 2}]


def test_gauge_is_not_differenced():
    assert counters.increments(Series("g", {}, [3, 8, 8], kind="gauge")) == [3, 8, 8]


def test_select_keeps_aggregate_disjoint_from_pod_and_route_slices():
    ss = [
        Series("m", {"reporter": "d", "code": "200"}, [0]),
        Series("m", {"reporter": "d", "pod": "p1"}, [0]),
        Series("m", {"reporter": "d", "route": "/x"}, [0]),
    ]
    sub = ["pod", "route"]
    assert [s.labels for s in counters.select(ss, "m", {"reporter": "d"}, sub)] == [{"reporter": "d", "code": "200"}]
    assert [s.labels.get("route") for s in counters.select(ss, "m", {}, sub, "route")] == ["/x"]


# ---- scenarios -------------------------------------------------------------------------------


def test_n_latency_burns_availability_does_not(fixtures_present):
    r = run("advanced/N")
    assert "watch" in decisions(r["latency"])
    assert set(decisions(r["availability"])) == {"none"}
    kinds = {t["kind"] for t in counters.anomaly_triggers(r, {})}
    assert "latency" in kinds and "availability" not in kinds


def test_latency_queueing_variant_pages_on_latency(fixtures_present):
    assert "page" in decisions(run("advanced/variants/latency-queueing")["latency"])


def test_merchant_visible_while_aggregate_healthy(fixtures_present):
    r = run("advanced/I")
    m = r["merchants"]["M-1007"]
    assert m["paging"] and not r["availability"]["paging"]
    assert m["aggregate_paging"] is False


def test_single_low_traffic_route_failure_does_not_page(fixtures_present):
    route = run("advanced/I")["routes"]["/v1/payments/payout"]
    assert not route["paging"]
    assert "low_traffic" in decisions(route)


def test_scrape_gap_reported_with_no_data_history(fixtures_present):
    r = run("advanced/I")
    assert [(g["from_point"], g["to_point"]) for g in r["gaps"]] == [(3920, 3921)]
    assert r["no_data"]["history"] == [{"fired_at_point": 3920, "cleared_at_point": 3922}]
    assert r["no_data"]["firing"] is False


def test_rejections_shown_not_added_and_trigger_dependency(fixtures_present):
    r = run("advanced/I")
    uo = next(x for x in r["rejections"] if x["labels"]["response_flags"] == "UO")
    assert uo["count_72h"] == 9200 and uo["added_to_availability"] is False
    assert any(t["kind"] == "dependency" for t in counters.anomaly_triggers(r, {}))


def test_every_tier_is_definitive_with_72h(fixtures_present):
    r = run("advanced/N")
    assert all(t["state"] != "INSUFFICIENT_DATA" for t in r["availability"]["tiers"] + r["latency"]["tiers"])


def test_latency_threshold_switch_recomputes(fixtures_present):
    tight = {**CFG, "latency": {**CFG["latency"], "threshold_ms": 100}}
    loose = run("advanced/N")["latency"]["windows"]["1h"]["error_rate"]
    assert run("advanced/N", tight)["latency"]["windows"]["1h"]["error_rate"] > loose


def test_threshold_that_is_not_a_bucket_is_invalid_not_guessed(fixtures_present):
    bad = {**CFG, "latency": {**CFG["latency"], "threshold_ms": 250}}
    lat = run("advanced/N", bad)["latency"]
    assert lat["validity"]["valid"] is False and "tiers" not in lat


def test_timeslices_strategy(fixtures_present):
    svc = {**CFG["services"]["payments-api"], "budgeting": "timeslices"}
    r = run("advanced/I", {**CFG, "services": {"payments-api": svc}})
    w = r["availability"]["windows"]["1h"]
    assert r["availability"]["strategy"] == "timeslices"
    assert w["total"] == 60 and 0 <= w["good"] <= 60


def test_inconsistent_buckets_are_reported():
    n = 10
    cum = lambda per: [per * i for i in range(n)]
    lab = {"reporter": "destination", "destination_service": "payments-api"}
    ss = [
        Series("istio_request_duration_milliseconds_bucket", {**lab, "le": "300"}, cum(10)),
        Series("istio_request_duration_milliseconds_bucket", {**lab, "le": "+Inf"}, cum(5)),  # +Inf < le=300
        Series("istio_request_duration_milliseconds_count", lab, cum(5)),
    ]
    _, info = counters._latency(ss, CFG)
    assert info["valid"] is False and info["windows"]["5m"]["monotonic"] is False


# ---- export -----------------------------------------------------------------------------------


def test_rules_export_parses_and_carries_config(tmp_path):
    import yaml

    from ops.adapters import rules_export

    rules_path, slo_path = rules_export.write(tmp_path, CFG)
    rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    names = {r.get("record") or r.get("alert") for g in rules["groups"] for r in g["rules"]}
    assert {"slo:sli_error:ratio_rate5m", "slo:sli_error:ratio_rate3d", "slo:objective:ratio"} <= names
    assert {f"SLOBurnTier{t}_availability" for t in (1, 2, 3, 4)} <= names
    assert "SLONoData_availability" in names
    merchant_t1 = next(r for g in rules["groups"] for r in g["rules"] if r.get("alert") == "SLOBurnTier1_merchant")
    assert f">= {CFG['low_traffic']['min_requests']}" in merchant_t1["expr"]  # low-traffic guard exported
    docs = list(yaml.safe_load_all(slo_path.read_text(encoding="utf-8")))
    slo = next(d for d in docs if d["kind"] == "SLO" and d["metadata"]["name"].endswith("availability"))
    assert slo["apiVersion"] == "openslo/v1" and slo["spec"]["objectives"][0]["target"] == 0.999


def _promtool() -> str | None:
    from ops.adapters.paths import REPO_ROOT

    local = [REPO_ROOT / "tools" / "bin" / n for n in ("promtool.exe", "promtool")]  # plan.md §14.2 Path B
    return shutil.which("promtool") or next((str(p) for p in local if p.exists()), None)


def test_rules_export_passes_promtool(tmp_path):
    """plan.md §8.2: the exported rules must load in Prometheus itself, not just parse as YAML."""
    from ops.adapters import rules_export

    promtool = _promtool()
    if promtool is None:
        pytest.skip("promtool not installed (tools/bin or PATH); see infra/BINARIES.md")
    rules_path, _ = rules_export.write(tmp_path, CFG)
    r = subprocess.run([promtool, "check", "rules", str(rules_path)], capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "SUCCESS" in r.stdout + r.stderr
