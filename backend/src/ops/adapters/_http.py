"""Shared HTTP plumbing for the live telemetry adapters: bounded GET with timeout, breaker and the query budget."""

from __future__ import annotations

from typing import Any

import httpx

from ._resilience import Bulkhead, CircuitBreaker, PermanentError, QueryBudget, Resilient, RetryBudget


class LiveBackend:
    def __init__(
        self,
        name: str,
        base_url: str,
        budget: QueryBudget,
        *,
        timeout_s: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.name, self.base_url, self.budget = name, base_url.rstrip("/"), budget
        self._client = httpx.Client(timeout=timeout_s, transport=transport)
        self.resilient = Resilient(
            name,
            CircuitBreaker(name, failure_threshold=3, reset_after_s=30),
            Bulkhead(name, max_concurrent=4, acquire_timeout_s=timeout_s),
            RetryBudget(2),
        )
        self.queries: list[dict[str, Any]] = []  # every issued query, for the evidence drawer

    def get_json(self, path: str, params: dict[str, Any] | None = None, *, what: str) -> Any:
        self.budget.take(f"{self.name}: {what}")
        url = f"{self.base_url}{path}"

        def call() -> Any:
            r = self._client.get(url, params=params)
            if 400 <= r.status_code < 500 and r.status_code not in (408, 429):
                raise PermanentError(f"{self.name} HTTP {r.status_code}: {r.text[:300]}")
            if r.status_code >= 400:
                raise ConnectionError(f"{self.name} HTTP {r.status_code}: {r.text[:200]}")
            return r.json()

        out = self.resilient.call(call)
        self.queries.append({"backend": self.name, "path": path, "params": params or {}, "what": what})
        return out

    def status(self) -> dict[str, Any]:
        return {
            **self.resilient.status(),
            "base_url": self.base_url,
            "queries": len(self.queries),
            "budget": self.budget.status(),
        }
