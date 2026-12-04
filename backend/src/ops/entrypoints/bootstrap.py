"""Composition root (plan.md §5.2): the only place that picks concrete adapters for the ports.

Without DATABASE_URL every durable route answers 503 DEGRADED_DEPENDENCY: actions fail closed rather than fall back
to process-local state (AGENTS.md: no process-local truth)."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass

from ops.adapters import policy_config
from ops.adapters.clock import WallClock
from ops.adapters.fixture import compact
from ops.application.bus import EventBus
from ops.application.commands import CommandService
from ops.application.queries import Queries
from ops.application.runs import LoadedDataset, RunService
from ops.domain.errors import DomainError
from ops.domain.policy import Policy
from ops.domain.ports import Clock, TransactionalStore


@dataclass
class Services:
    store: TransactionalStore
    commands: CommandService
    queries: Queries
    runs: RunService
    bus: EventBus
    policy: Policy


def load_fixture_dataset(name: str) -> LoadedDataset:
    path = compact.resolve(name)
    ds = compact.load(name)
    rows = [
        (r.timestamp, r.route, r.service, r.outcome, r.attempt_number, r.is_canary, r.mesh_rejected, r.latency_ms)
        for r in ds.requests
    ]
    reading = "corrected" if name.startswith("corrected/") else "legacy"
    return LoadedDataset(reading, hashlib.sha256(path.read_bytes()).hexdigest(), ds.window_start.isoformat(), rows)


def build(store: TransactionalStore, clock: Clock | None = None, policy: Policy | None = None) -> Services:
    clock = clock or WallClock()
    policy = policy or policy_config.load()
    bus = EventBus()
    return Services(
        store,
        CommandService(store, clock, policy, publish=bus.publish),
        Queries(store),
        RunService(store, clock, load_fixture_dataset),
        bus,
        policy,
    )


_services: Services | None = None


def get() -> Services:
    global _services
    if _services is None:
        url = os.environ.get("DATABASE_URL")
        if not url:
            raise DomainError(
                "DEGRADED_DEPENDENCY",
                "the shared store is not configured; actions fail closed",
                "Set DATABASE_URL and run `uv run python -m ops.entrypoints.cli migrate`.",
            )
        from ops.adapters.store.postgres import PostgresStore

        _services = build(PostgresStore(url))
    return _services


def override(services: Services | None) -> None:
    """Tests and the CLI inject a fully built set of services."""
    global _services
    _services = services
