"""Live bundle degradation (R7/R9): a backend outage or a spent query budget becomes a labelled gap, never a silent
partial result and never a crash of the whole analysis; only missing metrics are fatal."""

from __future__ import annotations

import httpx
import pytest

from ops.adapters._resilience import QueryBudget
from ops.adapters.telemetry import live as live_mod
from ops.adapters.telemetry import replay
from ops.adapters.telemetry.live import LiveTelemetry, LiveUnavailable

pytestmark = pytest.mark.usefixtures("fixtures_present")
ENDPOINTS = {"prometheus": "http://prom.test", "loki": "http://loki.test", "tempo": "http://tempo.test"}
STATE = {"dataset": "advanced/I", "replay_id": "advanced-I-1", "offset_ns": 0}


def handler_factory(*, tempo_get_status=200, prom_status=200):
    def handler(req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        if host == "prom.test":
            if prom_status != 200:
                return httpx.Response(prom_status, text="down")
            return httpx.Response(200, json={"data": {"result": []}})
        if host == "loki.test":
            return httpx.Response(
                200,
                json={
                    "data": {
                        "result": [
                            {
                                "stream": {"service_name": "payments-api"},
                                "values": [["1796240400000000000", "overflow"]],
                            }
                        ]
                    }
                },
            )
        if path == "/api/search":
            return httpx.Response(200, json={"traces": [{"traceID": f"{i:032x}"} for i in range(5)]})
        if tempo_get_status != 200:
            return httpx.Response(tempo_get_status, text="tempo down")
        return httpx.Response(200, json={"batches": []})

    return handler


@pytest.fixture(autouse=True)
def loaded(monkeypatch):
    monkeypatch.setattr(replay, "loaded", lambda: dict(STATE))
    monkeypatch.setattr(live_mod.replay, "loaded", lambda: dict(STATE))


def test_trace_backend_outage_is_a_labelled_gap_and_metrics_logs_still_load():
    lt = LiveTelemetry(ENDPOINTS, transport=httpx.MockTransport(handler_factory(tempo_get_status=503)))
    b = lt.load("advanced/I")
    assert b.spans == [] and len(b.logs) == 1
    assert any(g.startswith("traces: tempo degraded") for g in b.gaps)
    assert b.degraded and b.degraded[0]["adapter"] == "tempo"


def test_spent_query_budget_stops_fetching_and_says_how_many_traces_were_skipped():
    lt = LiveTelemetry(
        ENDPOINTS,
        budget=QueryBudget(len(live_mod.METRICS) + 2 + 2, 120),
        transport=httpx.MockTransport(handler_factory()),
    )
    b = lt.load("advanced/I")
    gap = next(g for g in b.gaps if "query budget" in g)
    assert "3 of 5 traces not fetched" in gap


def test_metrics_backend_outage_is_fatal_and_explicit():
    lt = LiveTelemetry(ENDPOINTS, transport=httpx.MockTransport(handler_factory(prom_status=503)))
    with pytest.raises(LiveUnavailable, match="prometheus"):
        lt.load("advanced/I")


def test_wrong_dataset_loaded_is_refused():
    lt = LiveTelemetry(ENDPOINTS, transport=httpx.MockTransport(handler_factory()))
    with pytest.raises(LookupError, match="advanced/I"):
        lt.load("advanced/K")
