"""Live telemetry adapters (R9): bounded queries, budget, gap semantics and the OTLP/Loki ACL, against mocked HTTP."""

from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from ops.adapters._http import LiveBackend
from ops.adapters._resilience import PermanentError, QueryBudget, QueryBudgetExceeded
from ops.adapters.loki import LokiQuery, normalise_stream
from ops.adapters.prometheus import PrometheusQuery
from ops.adapters.tempo import TempoQuery

T0 = datetime(2026, 12, 3, 0, 0, tzinfo=UTC)


def backend(name, handler, budget=None):
    return LiveBackend(name, "http://x.test", budget or QueryBudget(40, 120), transport=httpx.MockTransport(handler))


def test_prometheus_range_keeps_scrape_gaps_as_none_and_wraps_raw_samples():
    seen = {}

    def handler(req):
        seen.update({k: v[0] for k, v in parse_qs(urlparse(str(req.url)).query).items()})
        t = T0.timestamp()
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "resultType": "matrix",
                    "result": [{"metric": {"reporter": "source"}, "values": [[t, "1"], [t + 60, "2"], [t + 180, "5"]]}],
                },
            },
        )

    q = PrometheusQuery(backend("prometheus", handler))
    out = q.range("istio_requests_total", T0, T0 + timedelta(minutes=4), 60, raw_samples=True)
    assert seen["query"] == "last_over_time(istio_requests_total[59s])"
    assert out[0]["name"] == "istio_requests_total"  # function results lose __name__; the adapter restores it
    assert out[0]["values"] == [1.0, 2.0, None, 5.0, None]


def test_prometheus_refuses_unbounded_ranges():
    q = PrometheusQuery(backend("prometheus", lambda r: httpx.Response(500)))
    with pytest.raises(ValueError, match="exceeds"):
        q.range("up", T0, T0 + timedelta(hours=80), 60)


def test_query_budget_is_explicit_when_spent():
    b = QueryBudget(2, 120, clock=lambda: 0.0)
    b.take("a")
    b.take("b")
    with pytest.raises(QueryBudgetExceeded, match="2/2"):
        b.take("c")


def _vector() -> dict:
    return {"status": "success", "data": {"resultType": "vector", "result": []}}


def test_exact_query_is_cached_per_run_with_counters():
    calls = []

    def handler(req):
        calls.append(str(req.url))
        return httpx.Response(200, json=_vector())

    b = backend("prometheus", handler)
    q = PrometheusQuery(b)
    q.instant("up", T0)
    q.instant("up", T0)  # the exact same bounded query is served from the run's cache (R9)
    assert len(calls) == 1  # one network call, not two
    assert b.cache_status() == {"hits": 1, "entries": 1}
    assert b.status()["cache"] == {"hits": 1, "entries": 1}
    assert b.budget.status()["total"] == 1  # a cached hit costs no budget and is not re-issued
    assert len(b.queries) == 1


def test_query_cache_distinguishes_parameters():
    calls = []

    def handler(req):
        calls.append(str(req.url))
        return httpx.Response(200, json=_vector())

    b = backend("prometheus", handler)
    q = PrometheusQuery(b)
    q.instant("up", T0)
    q.instant("up", T0 + timedelta(minutes=1))
    assert len(calls) == 2
    assert b.cache_status() == {"hits": 0, "entries": 2}


def test_refresh_bypasses_the_cache_for_live_re_runs():
    calls = []

    def handler(req):
        calls.append(str(req.url))
        return httpx.Response(200, json=_vector())

    b = backend("prometheus", handler)
    q = PrometheusQuery(b)
    q.instant("up", T0)
    q.instant("up", T0, refresh=True)  # a live re-run must re-issue, never echo the stored copy
    assert len(calls) == 2
    assert b.cache_status() == {"hits": 0, "entries": 1}


def test_failed_queries_are_never_cached():
    calls = []

    def handler(req):
        calls.append(str(req.url))
        return httpx.Response(400, text="bad query")

    b = backend("prometheus", handler)
    q = PrometheusQuery(b)
    for _ in range(2):
        with pytest.raises(PermanentError):
            q.instant("up", T0)
    assert len(calls) == 2  # the second call still reached the backend
    assert b.cache_status() == {"hits": 0, "entries": 0}


def test_loki_acl_service_name_fallback_and_canonical_attribute_names():
    r = normalise_stream(
        {
            "service_name": "unknown_service",
            "Service_Name": "fx-rates-cache",
            "severity_text": "error",
            "db_system": "postgresql",
            "trace_id": "abc",
        },
        str(int(T0.timestamp() * 1e9)),
        "db pool exhausted",
    )
    assert r["service"] == "fx-rates-cache"  # exact; never trimmed to fx-rates
    assert r["attrs"]["db.system"] == "postgresql" and r["attrs"]["db_system"] == "postgresql"
    assert r["level"] == "ERROR" and r["trace_id"] == "abc" and r["time"] == T0


def test_loki_search_is_bounded_and_sorted():
    def handler(req):
        qs = parse_qs(urlparse(str(req.url)).query)
        assert qs["limit"] == ["500"]
        ns = int(T0.timestamp() * 1e9)
        return httpx.Response(
            200,
            json={
                "data": {
                    "result": [
                        {"stream": {"service_name": "payments-api"}, "values": [[str(ns + 2), "b"], [str(ns + 1), "a"]]}
                    ]
                }
            },
        )

    out = LokiQuery(backend("loki", handler)).search('{service_name=~".+"}', T0, T0 + timedelta(hours=1), 9999)
    assert [r["text"] for r in out] == ["a", "b"]


def test_tempo_protobuf_json_ids_and_enums_are_normalised():
    tid = bytes.fromhex("1bacb788f6226855f8add2be5ced19b3")
    sid = bytes.fromhex("f31053ae2f943d1f")

    def handler(req):
        return httpx.Response(
            200,
            json={
                "batches": [
                    {
                        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "payments-api"}}]},
                        "scopeSpans": [
                            {
                                "spans": [
                                    {
                                        "traceId": base64.b64encode(tid).decode(),
                                        "spanId": base64.b64encode(sid).decode(),
                                        "name": "ledger-service",
                                        "kind": "SPAN_KIND_CLIENT",
                                        "startTimeUnixNano": "1796240400000000000",
                                        "endTimeUnixNano": "1796240400010000000",
                                        "status": {"code": "STATUS_CODE_ERROR"},
                                        "attributes": [
                                            {"key": "http.status_code", "value": {"intValue": "503"}},
                                            {"key": "server.address", "value": {"stringValue": "ledger-service"}},
                                        ],
                                    }
                                ]
                            }
                        ],
                    }
                ]
            },
        )

    spans = TempoQuery(backend("tempo", handler)).get("x")
    s = spans[0]
    assert s["trace_id"] == tid.hex() and s["span_id"] == sid.hex()
    assert s["kind"] == "CLIENT" and s["otel_status"] == 2 and s["status"] == 503  # legacy key read
    assert s["orphan"] is True and s["peer"] == "ledger-service"


def test_replay_id_remap_is_reversible_and_distinct_per_replay():
    from ops.adapters.telemetry.replay import id_keys, xor_id

    tid, sid = "1bacb788f6226855f8add2be5ced19b3", "f31053ae2f943d1f"
    k1, k2 = id_keys("advanced-I-1"), id_keys("advanced-I-2")
    a, b = xor_id(tid, k1[0], 128), xor_id(tid, k2[0], 128)
    assert a != tid and a != b and len(a) == 32
    assert xor_id(a, k1[0], 128) == tid and xor_id(xor_id(sid, k1[1], 64), k1[1], 64) == sid
    assert xor_id("", k1[0], 128) == "" and xor_id(None, k1[0], 128) is None
