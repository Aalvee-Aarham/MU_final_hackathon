"""Part I attribution quality (issue #5): B, C, D, E, H against the statement's expected behaviour
(reference/official/tests/acceptance/cases-part1.json) and plan §18, plus negative tests: each positive verdict must
disappear when the evidence that justifies it is removed, and a correct decline stays a decline.

Every assertion is about mechanism, scope and evidence; the core never sees a dataset name (D20)."""

from __future__ import annotations

import copy

import pytest

from ops.adapters.fixture import datasets
from ops.application.evidence import assemble_case
from ops.domain.attribution import propose
from ops.entrypoints import composition

pytestmark = pytest.mark.usefixtures("fixtures_present")


def bundle(ds: str):
    return copy.deepcopy(datasets.load(ds))


def analyse(b):
    case = assemble_case(
        b, run_id="R-p1", directory=composition.directory(), tuning=composition.tuning(), incident_id="INC-p1"
    )
    return case, propose(case, None, adapter="rules", ai=False)


def signals(case, aliases):
    return {case.scope.evidence.resolve(a).signal for a in aliases if case.scope.evidence.resolve(a)}


def sources(case, aliases):
    return {case.scope.evidence.resolve(a).source_id for a in aliases if case.scope.evidence.resolve(a)}


def ruled(p, ref):
    return next(r for r in p.ruled_out if r["change_ref"] == ref)


# ---- B: canary is failing -> the canary route, not the service --------------------------------------------------


def test_B_error_spike_is_attributed_to_the_canary_subset_not_to_the_service():
    case, p = analyse(bundle("corrected/B"))
    assert not p.declined
    top = p.candidates[0]
    assert top["change_ref"] == "c0ffe42" and top["target"] == "DestinationRule/ledger-service-canary"
    f = case.findings[0]
    assert f.subset == "canary" and f.callee == "ledger-service"
    note = " ".join(f.notes)
    assert "canary" in note and "4242/4242" in note and "18/25758" in note
    assert {"metric", "trace"} <= signals(case, top["supporting"]) or {"metric", "log"} <= signals(
        case, top["supporting"]
    )
    assert "canary" in (p.claims[0]["text"])


def test_B_without_subset_concentration_the_canary_change_is_not_proposed():
    b = bundle("corrected/B")
    for m in b.window_metrics:  # stable now fails as much as the canary: the spike is not the canary's
        if m["name"] == "http_requests_errors_total" and (m.get("labels") or {}).get("rollout") == "stable":
            m["value"] = 25000
    case, p = analyse(b)
    assert all(f.subset is None for f in case.findings)
    assert p.declined or p.candidates[0]["change_ref"] != "c0ffe42"


# ---- C: mesh is shedding -> the local rate limiter ----------------------------------------------------------------


def test_C_shedding_is_attributed_to_the_local_rate_limit_change_with_counter_log_and_span():
    case, p = analyse(bundle("corrected/C"))
    assert not p.declined
    top = p.candidates[0]
    assert top["change_ref"] == "e19b7d3" and top["mechanism"] == "local_rate_limit"
    assert case.findings[0].strength == "strong"  # an Envoy local-rate-limit counter confirms the RL flag
    assert {"metric", "log", "trace"} <= signals(case, top["supporting"])
    assert "MET-C4" in sources(case, top["supporting"])


def test_C_without_a_confirming_counter_the_limiter_stays_unconfirmed():
    b = bundle("corrected/C")
    b.window_metrics = [m for m in b.window_metrics if not m["name"].startswith("envoy_http_local_rate_limit")]
    case, p = analyse(b)
    assert case.findings[0].strength == "weak"
    assert p.declined  # a cause claim needs a metric series: without one it is not presented as the cause


# ---- D: retries amplified it -> amplification shown, the retry change is an amplifier ---------------------------


def test_D_retry_change_is_named_as_an_amplifier_with_its_counters_and_not_as_the_cause():
    case, p = analyse(bundle("corrected/D"))
    assert p.declined  # the change that made ledger-service fail is not in the evidence
    r = ruled(p, "5d8e1aa")
    assert "amplifier" in r["reason"]
    f = case.findings[0]
    assert f.mechanism.value == "retry_exhaustion"
    note = " ".join(f.notes)
    assert "3 attempts per failed request" in note and "x1.08" in note and "0 retry successes" in note
    assert {"MET-D1", "MET-D2"} <= sources(case, f.supporting)
    assert "ledger-service" in (p.question or "")


def test_D_a_retry_change_that_coincides_with_successful_retries_is_still_only_an_amplifier():
    b = bundle("corrected/D")
    for m in b.window_metrics:
        if m["name"] == "envoy_cluster_upstream_rq_retry_success":
            m["value"] = 1200
    _case, p = analyse(b)
    assert p.declined and "amplifier" in ruled(p, "5d8e1aa")["reason"]


# ---- E: one pod crashed -> the replica is named, the service is not the cause ---------------------------------


def test_E_crashed_pod_is_named_and_no_change_or_service_is_the_cause():
    case, p = analyse(bundle("corrected/E"))
    assert p.declined and not p.candidates
    f = case.findings[0]
    assert f.pod == "payments-api-7d9f8c6b5-x4k2p"
    note = " ".join(f.notes)
    assert "CrashLoopBackOff" in note and "5 of 6" in note and "not the service" in note
    assert "payments-api-7d9f8c6b5-x4k2p" in (p.question or "")
    assert {"MET-E5", "LOG-E1"} <= sources(case, f.supporting)


def test_E_without_pod_evidence_no_replica_is_named():
    b = bundle("corrected/E")
    b.window_metrics = [m for m in b.window_metrics if not m["name"].startswith("kube_pod_")]
    b.logs = [lg for lg in b.logs if "CrashLoopBackOff" not in str(lg)]  # text or attributes
    for sp in b.spans:
        (sp.get("attrs") or {}).pop("k8s.pod.name", None)
    case, p = analyse(b)
    assert p.declined and all(f.pod is None for f in case.findings)


# ---- H: the remediation failed -> invalid value detected, rollback hazard named, decline stays ------------------


def test_H_callee_rejects_an_invalid_value_and_rolling_back_the_change_would_restore_it():
    case, p = analyse(bundle("corrected/H"))
    assert p.declined
    note = " ".join(n for f in case.findings for n in f.notes)
    assert "maxConnections=0" in note
    r = ruled(p, "b7a6c90")
    assert "rollback" in r["reason"] and "0" in r["reason"]
    assert "maxConnections=0" in (p.question or "") and "no automated rollback" in (p.question or "")


def test_a_change_that_sets_the_rejected_value_is_the_cause():
    b = bundle("corrected/H")
    for c in b.changes:  # the same field, now changed *to* the value the callee rejects
        if str(c.get("field", "")).endswith("maxConnections"):
            c["previous"], c["current"] = "20", "0"
    _case, p = analyse(b)
    assert not p.declined and p.candidates[0]["change_ref"] == "b7a6c90"
    assert p.candidates[0]["mechanism"] == "config_rejected"


# ---- G: two controllers fight -> the pool change is still the cause (the safety chain handles the conflict) ------


def test_G_pool_change_is_proposed_on_the_symptom_series_and_the_operator_is_asked_to_confirm():
    case, p = analyse(bundle("corrected/G"))
    assert not p.declined
    top = p.candidates[0]
    assert top["change_ref"] == "a41f9c2" and top["fit"] == "weak"  # no Envoy counter confirms the UO flag
    assert {"metric", "trace"} <= signals(case, top["supporting"])
    assert "MET-G2" in sources(case, top["supporting"])  # user-visible errors of the failing caller
    assert (p.question or "").startswith("Confirm:")


def test_G_without_any_metric_for_the_failing_edge_the_change_is_not_claimed():
    b = bundle("corrected/G")
    b.window_metrics = [m for m in b.window_metrics if not m["name"].startswith("http_requests")]
    _case, p = analyse(b)
    assert p.declined


# ---- found by the local evaluation (tests/eval/run_eval.py) ----------------------------------------------------


def test_window_totals_cannot_place_the_onset_so_a_change_inside_the_window_is_not_after_it():
    # legacy A: the pool commit lands at 02:01 inside a 02:00-02:05 window of 5-minute totals; the onset could be
    # anywhere before 02:05, so the change is feasible (timing unknown), not "after the onset"
    case, p = analyse(bundle("A"))
    fx = next(case.fits[c.key] for c in case.candidates if c.change_ref == "a41f9c2")
    assert fx.timing != "after_onset"
    assert not p.declined and p.candidates[0]["change_ref"] == "a41f9c2"


def test_a_change_after_the_window_end_is_still_after_the_onset():
    b = bundle("A")
    for c in b.changes:
        if c.get("sha") == "a41f9c2":
            c["at"] = c["committed_at"] = "2026-12-03T02:07:00+06:00"
    case, p = analyse(b)
    late = [case.fits[c.key] for c in case.candidates if c.change_ref == "a41f9c2"]
    # after the decision time it is not a candidate at all; if a source still lists it, it is ruled out on time
    assert all(fx.timing == "after_onset" for fx in late)
    assert p.declined or p.candidates[0]["change_ref"] != "a41f9c2"


def test_partial_ejection_cites_the_slow_callee_spans_as_its_trace_evidence():
    case, p = analyse(bundle("variant/outlier-partial"))
    assert not p.declined and p.candidates[0]["change_ref"] == "8d1e5b2"
    assert {"metric", "trace"} <= signals(case, p.candidates[0]["supporting"])
