"""Shared HTTP plumbing for the live telemetry adapters: bounded GET with timeout, breaker, the query budget and
the per-run exact-query cache (R9: "cache exact query per run, record counters")."""

from __future__ import annotations

from typing import Any

import httpx

from ._resilience import Bulkhead, CircuitBreaker, PermanentError, QueryBudget, Resilient, RetryBudget


def _key(path: str, params: dict[str, Any] | None) -> tuple[str, tuple[tuple[str, Any], ...]]:
    """Freeze a GET into a hashable exact-query key: same path and the same parameter values."""
    items = sorted((k, tuple(v) if isinstance(v, (list, tuple)) else v) for k, v in (params or {}).items())
    return path, tuple(items)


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
        self.cache_hits = 0
        self._cache: dict[tuple[str, tuple[tuple[str, Any], ...]], Any] = {}  # exact query -> result, this run only

    def get_json(self, path: str, params: dict[str, Any] | None = None, *, what: str, refresh: bool = False) -> Any:
        """A hit is served without network, budget or breaker. `refresh=True` bypasses the cache: a live re-run
        (plan.md §11.2) must never echo the run's stored copy. Only successful results are cached."""
        key = _key(path, params)
        if not refresh and key in self._cache:
            self.cache_hits += 1
            return self._cache[key]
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
        self._cache[key] = out
        return out

    def cache_status(self) -> dict[str, int]:
        """R9 counters for this run: hits served and distinct exact queries held."""
        return {"hits": self.cache_hits, "entries": len(self._cache)}

    def status(self) -> dict[str, Any]:
        return {
            **self.resilient.status(),
            "base_url": self.base_url,
            "queries": len(self.queries),
            "budget": self.budget.status(),
            "cache": self.cache_status(),
        }
