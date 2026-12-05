"""Outbound adapter isolation (docs/architecture/overview.md): timeout (set by each client), 3-state circuit breaker, semaphore
bulkhead and a per-incident retry budget. No retries on permanent errors or on ambiguous non-idempotent effects;
callers mark those by raising PermanentError (or by passing retryable=False)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any, Self, TypeVar

T = TypeVar("T")


class CircuitOpen(Exception):
    pass


class BulkheadFull(Exception):
    pass


class PermanentError(Exception):
    """A failure that a retry cannot fix (4xx, invalid query, non-idempotent effect with unknown outcome)."""


class CircuitBreaker:
    def __init__(
        self,
        name: str,
        failure_threshold: int = 3,
        reset_after_s: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.name, self.threshold, self.reset_after, self.clock = name, failure_threshold, reset_after_s, clock
        self.state = "closed"
        self.failures = 0
        self.opened_at: float | None = None
        self.last_error: str | None = None
        self._lock = threading.Lock()

    def before_call(self) -> None:
        with self._lock:
            if self.state == "open":
                if self.opened_at is not None and self.clock() - self.opened_at >= self.reset_after:
                    self.state = "half_open"  # allow one trial call
                else:
                    raise CircuitOpen(f"{self.name}: circuit open after {self.failures} failures ({self.last_error})")

    def record_success(self) -> None:
        with self._lock:
            self.state, self.failures, self.opened_at = "closed", 0, None

    def record_failure(self, error: str = "") -> None:
        with self._lock:
            self.failures += 1
            self.last_error = error or self.last_error
            if self.state == "half_open" or self.failures >= self.threshold:
                self.state, self.opened_at = "open", self.clock()


class Bulkhead:
    def __init__(self, name: str, max_concurrent: int = 4, acquire_timeout_s: float = 1.0) -> None:
        self.name, self.max_concurrent, self.timeout = name, max_concurrent, acquire_timeout_s
        self._sem = threading.BoundedSemaphore(max_concurrent)
        self.rejected = 0

    def __enter__(self) -> Self:
        if not self._sem.acquire(timeout=self.timeout):
            self.rejected += 1
            raise BulkheadFull(f"{self.name}: {self.max_concurrent} concurrent calls already in flight")
        return self

    def __exit__(self, *exc: object) -> None:
        self._sem.release()


class RetryBudget:
    def __init__(self, retries: int) -> None:
        self.total = retries
        self.remaining = retries
        self._lock = threading.Lock()

    def take(self) -> bool:
        with self._lock:
            if self.remaining <= 0:
                return False
            self.remaining -= 1
            return True


class Resilient:
    """Wrap one outbound dependency: breaker -> bulkhead -> call, with retries drawn from a shared budget."""

    def __init__(self, name: str, breaker: CircuitBreaker, bulkhead: Bulkhead, retry_budget: RetryBudget) -> None:
        self.name, self.breaker, self.bulkhead, self.retry_budget = name, breaker, bulkhead, retry_budget
        self.calls = self.errors = 0

    def call(self, fn: Callable[[], T], retryable: bool = True, no_retry: tuple[type[BaseException], ...] = ()) -> T:
        """`no_retry` lists errors that are failures but not worth repeating (e.g. a timeout on a slow model)."""
        while True:
            self.breaker.before_call()
            try:
                with self.bulkhead:
                    self.calls += 1
                    result = fn()
            except PermanentError as exc:
                self.errors += 1
                self.breaker.record_failure(str(exc)[:200])
                raise
            except Exception as exc:
                self.errors += 1
                self.breaker.record_failure(f"{type(exc).__name__}: {str(exc)[:200]}")
                if (
                    retryable
                    and not isinstance(exc, no_retry)
                    and self.breaker.state != "open"
                    and self.retry_budget.take()
                ):
                    continue
                raise
            self.breaker.record_success()
            return result

    def status(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "breaker": self.breaker.state,
            "failures": self.breaker.failures,
            "last_error": self.breaker.last_error,
            "calls": self.calls,
            "errors": self.errors,
            "bulkhead_max": self.bulkhead.max_concurrent,
            "bulkhead_rejected": self.bulkhead.rejected,
            "retry_budget_remaining": self.retry_budget.remaining,
            "retry_budget_total": self.retry_budget.total,
        }


class QueryBudgetExceeded(Exception):
    """The per-incident query budget is spent (plan.md §11.2: default 40 queries per 2 minutes)."""


class QueryBudget:
    """Bounded amplification for live backends: at most `max_queries` per sliding `window_s`, counted per incident
    and shown with the evidence. Exhaustion is an explicit error, never a silent partial result."""

    def __init__(
        self, max_queries: int = 40, window_s: float = 120.0, clock: Callable[[], float] | None = None
    ) -> None:
        self.max_queries, self.window_s = max_queries, window_s
        self._clock = clock or time.monotonic
        self._calls: list[float] = []
        self.total = 0

    def take(self, what: str) -> None:
        now = self._clock()
        self._calls = [t for t in self._calls if now - t < self.window_s]
        if len(self._calls) >= self.max_queries:
            raise QueryBudgetExceeded(
                f"query budget spent: {len(self._calls)}/{self.max_queries} in {self.window_s:.0f}s (next: {what})"
            )
        self._calls.append(now)
        self.total += 1

    def status(self) -> dict[str, Any]:
        now = self._clock()
        used = len([t for t in self._calls if now - t < self.window_s])
        return {"used_in_window": used, "max_queries": self.max_queries, "window_s": self.window_s, "total": self.total}
