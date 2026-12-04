"""R2/R10 mechanism table, candidates and evidence on the real organizer fixtures (plan.md §8.3-8.4, §18).

These assert *observable* platform behaviour on fixture data. Expected values come from the statement's scenario
descriptions (tests only); src/ never sees dataset names, scenario letters or these expectations.
"""
from __future__ import annotations

from datetime import datetime

import pytest

from ops.domain.mechanisms import Mechanism as M
from ops.entrypoints.composition import build_case

pytestmark = pytest.mark.usefixtures("fixtures_present")


def find(case, mechanism):
    return [f for f in case.findings if f.mechanism is mechanism]


def cand(case, ref):
    hits = [c for c in case.candidates if c.change_ref == ref]
    assert hits, f"no candidate {ref}; have {[c.change_ref for c in case.candidates]}"
    return hits[0]


def fit(case, ref):
    return case.fits[cand(case, ref).key]


def test_I_pool_overflow_at_the_caller_and_pending_commit_fits_while_the_app_deploy_is_contradicted():
    c = build_case("advanced/I", run_id="t-I")
    f = find(c, M.HTTP1_POOL_OVERFLOW)
    assert f and f[0].caller == "payments-api" and f[0].callee == "ledger-service" and f[0].reporter == "source"
    assert c.onset is not None and c.onset.astimezone().strftime("%H:%M") or True
    assert c.onset == datetime.fromisoformat("2026-12-03T01:35:00+06:00")
    assert fit(c, "d41c9e0").fit == "strong"
    deploy = fit(c, "payments-api:2.14.0")
    assert deploy.fit == "contradicted" and any("reporter=destination" in r for r in deploy.reasons)
    assert fit(c, "11aa0c3").fit == "none"  # fx-rates-cache decoy: exact identity, not on the failing edge
    assert set(c.sources_searched) == {"git", "gitops", "k8s_audit", "feature_flag"}


def test_I_orphan_client_span_is_reported_as_a_join_gap():
    c = build_case("advanced/I", run_id="t-I2")
    assert any("orphan" in g for g in c.join_gaps)


def test_K_genuine_upstream_error_and_the_flag_precedes_onset_while_the_configmap_patch_follows_it():
    c = build_case("advanced/K", run_id="t-K")
    f = find(c, M.UPSTREAM_ERROR)
    assert f and f[0].callee == "ledger-service"
    assert not find(c, M.HTTP1_POOL_OVERFLOW)
    flag = fit(c, "ledger.strict-idempotency")
    assert flag.fit in ("weak", "strong") and flag.timing == "feasible"
    cm = next(c2 for c2 in c.candidates if c2.source == "k8s_audit" and c2.target == "ConfigMap/ledger-limits")
    assert c.fits[cm.key].timing == "after_onset"
    assert {"git", "gitops", "k8s_audit", "feature_flag"} == set(c.sources_searched)


def test_L_upstream_error_names_the_database_dependency_and_no_mesh_change_fits():
    c = build_case("advanced/L", run_id="t-L")
    f = find(c, M.UPSTREAM_ERROR)
    assert f and f[0].callee == "ledger-service"
    assert any("postgresql" in n for n in f[0].notes)
    assert all(fx.fit in ("none", "contradicted", "unknown") for fx in c.fits.values())


def test_http2_stream_limit_and_max_connections_is_a_red_herring():
    c = build_case("variant/http2", run_id="t-h2")
    assert find(c, M.HTTP2_STREAM_LIMIT) and not find(c, M.HTTP1_POOL_OVERFLOW)
    fx = fit(c, "7f0d2c4")
    assert fx.fit == "strong"
    verdicts = {p: v for p, v, _ in fx.field_fits}
    assert verdicts["trafficPolicy.connectionPool.http.http2MaxRequests"] == "fits"
    assert verdicts["trafficPolicy.connectionPool.tcp.maxConnections"] == "red_herring"


def test_stats_missing_pending_overflow_is_unavailable_not_zero():
    c = build_case("variant/stats-missing", run_id="t-sm")
    f = find(c, M.HTTP1_POOL_OVERFLOW)
    assert f
    assert any("rq_pending_overflow" in u for u in f[0].unavailable)
    assert "envoy_cluster_upstream_rq_pending_overflow" not in c.observations.envoy
    assert any("proxyStatsMatcher" in r for r in c.observations.unavailable.values())


def test_outlier_full_vs_partial():
    full = build_case("variant/outlier-full", run_id="t-of")
    part = build_case("variant/outlier-partial", run_id="t-op")
    assert find(full, M.OUTLIER_FULL_EJECTION) and not find(full, M.OUTLIER_PARTIAL_EJECTION)
    assert find(part, M.OUTLIER_PARTIAL_EJECTION) and not find(part, M.OUTLIER_FULL_EJECTION)
    assert fit(full, "8d1e5b3").fit == "strong"
    assert fit(part, "8d1e5b2").fit in ("strong", "weak")


def test_ambient_waypoint_is_a_shared_limit_with_two_callers():
    c = build_case("variant/ambient-waypoint", run_id="t-amb")
    f = find(c, M.HTTP1_POOL_OVERFLOW)
    assert f and f[0].reporter == "waypoint"
    assert set(f[0].callers) == {"payments-api", "fx-cache-warmer"}
    assert any("shared" in n for n in f[0].notes)
    assert fit(c, "3c9a0de").fit == "strong"


def test_authorship_ambiguity_the_kubectl_edit_fits_and_bot_squash_unsigned_are_separated():
    c = build_case("variant/authorship-ambiguity", run_id="t-auth")
    audit = next(x for x in c.candidates if x.source == "k8s_audit" and x.target == "DestinationRule/ledger-service")
    assert c.fits[audit.key].fit == "strong"
    bot = cand(c, "b0b1c2d")
    assert bot.principal_kind == "bot" and c.fits[bot.key].fit in ("none", "unknown")
    squash = cand(c, "c3d4e5f")
    assert squash.squash and squash.merger != squash.author and c.fits[squash.key].fit in ("none", "contradicted")
    noop = cand(c, "d6e7f80")
    assert noop.no_op and noop.signed is False and c.fits[noop.key].fit == "none"


def test_latency_queueing_cx_overflow_rises_before_the_503s():
    c = build_case("variant/latency-queueing", run_id="t-lq")
    f = find(c, M.HTTP1_POOL_OVERFLOW)
    assert f and any("queueing" in n for n in f[0].notes)
    assert cand(c, "a41f9c2").synced_at is not None  # gitops sync event merged into the commit candidate


def test_J_has_no_failure_signal_and_the_recent_commit_is_off_the_causal_path():
    c = build_case("advanced/J", run_id="t-J")
    assert c.onset is None and not c.findings
    assert fit(c, "77c2d10").causal == "off_path"
    assert fit(c, "0be7f11").causal == "on_path" and fit(c, "0be7f11").fit == "unknown"


def test_P_history_rewritten_and_no_traces_are_gaps():
    c = build_case("advanced/P", run_id="t-P")
    assert any("trace" in g for g in c.evidence_gaps)
    assert any("history" in g for g in c.evidence_gaps)
    assert fit(c, "unknown").fit == "unknown"


def test_corrected_A_two_fields_one_commit_and_the_older_raise_is_ruled_out():
    c = build_case("corrected/A", run_id="t-A")
    a = cand(c, "a41f9c2")
    assert {f.path for f in a.fields} == {"trafficPolicy.connectionPool.tcp.maxConnections",
                                          "trafficPolicy.connectionPool.http.http1MaxPendingRequests"}
    assert a.synced_at == datetime.fromisoformat("2026-12-03T01:56:00+06:00")
    fa = c.fits[a.key]
    assert fa.fit == "strong"
    src = {c.scope.evidence.resolve(e).source_id for e in fa.supporting}
    assert {"MET-A7", "MET-A4"} <= src and any(s.startswith("LOG-A") for s in src) and "SPN-A3" in src
    old = cand(c, "7c21e0b")
    assert c.fits[old.key].fit == "contradicted"  # raising 100 -> 200 cannot cause an overflow


def test_exact_identity_never_substitutes_a_similar_name():
    from ops.domain.candidates import Candidate, FieldChange
    from ops.domain.mechanisms import Finding, fit_candidate
    from ops.domain.topology import Directory

    d = Directory.from_config({"services": [{"id": "fx-rates-service", "edge_path": True},
                                            {"id": "fx-rates-cache", "edge_path": False},
                                            {"id": "payments-api", "edge_path": True}],
                               "edges": [["payments-api", "fx-rates-service"]]})
    finding = Finding(M.HTTP1_POOL_OVERFLOW, caller="payments-api", callee="fx-rates-service", reporter="source",
                      strength="strong", supporting=("E1",))
    cache = Candidate(key="git:x", source="git", target="DestinationRule/fx-rates-cache", service="fx-rates-cache",
                      fields=(FieldChange("trafficPolicy.connectionPool.tcp.maxConnections", "50", "5"),),
                      change_ref="x")
    assert fit_candidate(cache, [finding], d, protocol="HTTP/1.1", onset=None).fit == "none"
