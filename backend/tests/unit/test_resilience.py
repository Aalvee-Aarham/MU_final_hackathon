"""Outbound adapter isolation (plan.md §5.2 _resilience): breaker, bulkhead, retry budget."""

from __future__ import annotations

import threading

import pytest

from ops.adapters._resilience import (
    Bulkhead,
    BulkheadFull,
    CircuitBreaker,
    CircuitOpen,
    PermanentError,
    Resilient,
    RetryBudget,
)


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def test_breaker_opens_after_threshold_then_half_opens_and_closes():
    clock = FakeClock()
    br = CircuitBreaker("llm", failure_threshold=2, reset_after_s=30, clock=clock)
    assert br.state == "closed"
    br.record_failure()
    assert br.state == "closed"
    br.record_failure()
    assert br.state == "open"
    with pytest.raises(CircuitOpen):
        br.before_call()
    clock.t = 31
    br.before_call()  # one trial call allowed
    assert br.state == "half_open"
    br.record_success()
    assert br.state == "closed"


def test_breaker_reopens_when_half_open_trial_fails():
    clock = FakeClock()
    br = CircuitBreaker("llm", failure_threshold=1, reset_after_s=10, clock=clock)
    br.record_failure()
    clock.t = 11
    br.before_call()
    br.record_failure()
    assert br.state == "open"


def test_bulkhead_rejects_when_full():
    bh = Bulkhead("loki", max_concurrent=1, acquire_timeout_s=0.01)
    gate = threading.Event()
    started = threading.Event()

    def hold():
        with bh:
            started.set()
            gate.wait(1)

    t = threading.Thread(target=hold)
    t.start()
    started.wait(1)
    with pytest.raises(BulkheadFull), bh:
        pass
    gate.set()
    t.join()


def test_retry_budget_is_spent_and_permanent_errors_are_not_retried():
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        raise TimeoutError("slow")

    r = Resilient("prom", CircuitBreaker("prom", 10, 30), Bulkhead("prom", 2, 0.1), RetryBudget(2))
    with pytest.raises(TimeoutError):
        r.call(flaky)
    assert calls["n"] == 3  # first try + 2 retries from the budget
    assert r.retry_budget.remaining == 0

    calls["n"] = 0

    def permanent():
        calls["n"] += 1
        raise PermanentError("400 bad request")

    r2 = Resilient("prom", CircuitBreaker("prom", 10, 30), Bulkhead("prom", 2, 0.1), RetryBudget(5))
    with pytest.raises(PermanentError):
        r2.call(permanent)
    assert calls["n"] == 1


def test_status_is_reportable():
    r = Resilient("tempo", CircuitBreaker("tempo", 3, 30), Bulkhead("tempo", 4, 0.1), RetryBudget(3))
    s = r.status()
    assert s["name"] == "tempo" and s["breaker"] == "closed" and s["retry_budget_remaining"] == 3
