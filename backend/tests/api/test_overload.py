"""Per-process overload guard: above API_MAX_IN_FLIGHT requests in flight, an API instance answers 503 with
Retry-After for the excess only (uvicorn's --limit-concurrency counts open connections and, once exceeded, rejects
every request, measured 2026-12-05). Health and readiness are exempt so the LB does not eject an instance for being
busy. The counter is a resource guard, not application state."""

from __future__ import annotations

from fastapi.testclient import TestClient

from ops.entrypoints import api

client = TestClient(api.app)


def test_requests_above_the_cap_get_503_with_retry_after_and_health_is_exempt():
    guard = api.IN_FLIGHT
    held = [guard.try_enter() for _ in range(guard.limit)]  # simulate a full instance
    assert all(held)
    try:
        r = client.get("/services")
        assert r.status_code == 503 and r.headers["Retry-After"] == "1"
        assert r.json()["error"] == "DEGRADED_DEPENDENCY" and "busy" in r.json()["message"]
        assert client.get("/healthz").status_code == 200  # liveness is not overload
    finally:
        for _ in held:
            guard.leave()
    assert client.get("/services").status_code == 200  # capacity back, requests served again


def test_a_failing_request_releases_its_slot():
    before = api.IN_FLIGHT.current
    client.get("/incidents/INC-none")  # 403/404 path still releases the slot
    assert api.IN_FLIGHT.current == before
