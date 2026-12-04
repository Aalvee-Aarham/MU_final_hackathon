"""Contract test (R9, Stream 2 task 6 "done"): switching the telemetry source from the fixture file to the live
Prometheus/Loki/Tempo stack gives equivalent results on covered data.

Requires the stack (`docker compose -f infra/compose.telemetry.yml up -d`) loaded with scenario I
(`bash infra/otel/load-dataset.sh I`); otherwise skipped with the reason. Differences that are expected and asserted:
the Collector's tail sampler keeps every error trace but only ~10% of the rest, so live spans are a subset.
"""
from __future__ import annotations

import re
import time

import httpx
import pytest

from ops.adapters import config_yaml
from ops.adapters.telemetry import replay
from ops.domain.attribution import propose
from ops.entrypoints import composition

DATASET = "advanced/I"


def _stack_ready() -> str | None:
    state = replay.loaded()
    if not state or state.get("dataset") != DATASET:
        return f"live stack not loaded with {DATASET} (run infra/otel/load-dataset.sh I)"
    ep = config_yaml.load("adapters").get("endpoints") or {}
    for name, path in (("prometheus", "/-/ready"), ("loki", "/ready"), ("tempo", "/ready")):
        try:
            if httpx.get(str(ep[name]) + path, timeout=2).status_code != 200:
                return f"{name} not ready"
        except httpx.HTTPError as exc:
            return f"{name} unreachable: {exc}"
    return None


@pytest.fixture(scope="module")
def cases():
    reason = _stack_ready()
    if reason:
        pytest.skip(reason)
    fx = composition.build_case(DATASET, run_id=f"contract-fx-{time.time_ns()}", source="fixture")
    lv = composition.build_case(DATASET, run_id=f"contract-lv-{time.time_ns()}", source="live")
    return fx, lv


def test_same_onset_window_and_findings(cases):
    fx, lv = cases
    assert lv.onset == fx.onset and lv.window == fx.window
    sig = lambda c: [(f.mechanism, f.caller, f.callee, f.reporter, f.strength) for f in c.findings]
    assert sig(lv) == sig(fx)


def test_same_candidate_fits(cases):
    fx, lv = cases
    fits = lambda c: {x.change_ref: (c.fits[x.key].fit, c.fits[x.key].timing, c.fits[x.key].causal)
                      for x in c.candidates}
    assert fits(lv) == fits(fx)


# Fixture series the live adapter does not query: other latency buckets (only le=300 feeds the slow-request share)
# and the per-merchant SLI (Stream 1, R8). Listed so that a new uncovered series fails this test.
UNCOVERED = re.compile(r'^(payments_requests_total\{|istio_request_duration_milliseconds_bucket\{.*le="(100|1000|\+Inf)")')


def test_covered_metric_evidence_is_identical(cases):
    fx, lv = cases
    m = lambda c: {r.summary for r in c.scope.evidence.records() if r.signal == "metric"}
    assert m(lv) <= m(fx)
    assert all(UNCOVERED.match(x) for x in m(fx) - m(lv)), sorted(m(fx) - m(lv))
    assert all(r.adapter == "live" and r.provenance == "live" for r in lv.scope.evidence.records()
               if r.signal != "change")


def test_logs_identical_and_spans_are_the_sampled_subset_with_every_error_kept(cases):
    fx, lv = cases
    logs = lambda c: sorted(r.summary for r in c.scope.evidence.records() if r.signal == "log")
    assert logs(lv) == logs(fx)
    span_ids = lambda c, pred=lambda s: True: {s.evidence and c.scope.evidence.resolve(s.evidence).source_id
                                               for s in c.observations.spans if pred(s)}
    assert span_ids(lv) <= span_ids(fx)
    is_error = lambda s: (s.status or 0) >= 500
    assert span_ids(fx, is_error) <= span_ids(lv)


def test_same_attribution_from_either_source(cases):
    fx, lv = cases
    pf, pl = propose(fx, None, adapter="analyzer", ai=False), propose(lv, None, adapter="analyzer", ai=False)
    assert (pl.declined, [c["change_ref"] for c in pl.candidates]) == (pf.declined, [c["change_ref"] for c in
                                                                                       pf.candidates])
    # aliases are assigned per run in arrival order, so compare join gaps by the records they name
    by_source = lambda c, text: re.sub(r"\bE\d+\b", lambda m: c.scope.evidence.resolve(m.group(0)).source_id,
                                       text)
    assert [by_source(lv, g) for g in lv.join_gaps] == [by_source(fx, g) for g in fx.join_gaps]


def test_config_switch_selects_the_live_source(monkeypatch):
    """`config/adapters.yaml` metrics: prometheus routes build_case to the live stack; nothing else changes."""
    real = config_yaml.load

    def fake(name):
        cfg = dict(real(name))
        if name == "adapters":
            cfg["metrics"] = "prometheus"
        return cfg
    monkeypatch.setattr(composition.config_yaml, "load", fake)
    assert composition.telemetry_source() == "live"
    monkeypatch.setattr(composition.config_yaml, "load", real)
    assert composition.telemetry_source() == "fixture"
