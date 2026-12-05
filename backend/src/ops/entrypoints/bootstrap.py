"""Composition root (plan.md §5.2): the only place that picks concrete adapters for the ports.

Without DATABASE_URL every durable route answers 503 DEGRADED_DEPENDENCY: actions fail closed rather than fall back
to process-local state (AGENTS.md: no process-local truth)."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ops.adapters import config_yaml, policy_config
from ops.adapters.clock import WallClock
from ops.adapters.fixture import compact
from ops.adapters.paths import REPO_ROOT
from ops.adapters.remediation.plant import SimulatedPlant
from ops.application.alerts import AlertService
from ops.application.bus import EventBus
from ops.application.commands import CommandService
from ops.application.execution import Executor, WorkerConfig
from ops.application.platform import PlatformStatus
from ops.application.queries import Queries
from ops.application.runs import LoadedDataset, RunService
from ops.application.saga import Saga
from ops.application.stages import StageRunner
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
    clock: Clock
    plant: SimulatedPlant
    alerts: AlertService
    platform: PlatformStatus


def load_fixture_dataset(name: str) -> LoadedDataset:
    from ops.adapters.fixture import datasets

    path = datasets.path_for(name)  # raises NOT_FOUND; never substitutes another dataset
    if datasets.is_counters(name):
        # Part II carries 72 h counters and OTLP, not request rows: the run stores no rows and the stages read the file
        bundle = datasets.load(name)
        return LoadedDataset(
            "advanced", hashlib.sha256(path.read_bytes()).hexdigest(), bundle.window_start.isoformat(), []
        )
    ds = compact.load(name)
    rows = [
        (r.timestamp, r.route, r.service, r.outcome, r.attempt_number, r.is_canary, r.mesh_rejected, r.latency_ms)
        for r in ds.requests
    ]
    reading = ds.reading  # corrected/<X>, a custom scenario's own label, else the labelled legacy reading
    return LoadedDataset(reading, hashlib.sha256(path.read_bytes()).hexdigest(), ds.window_start.isoformat(), rows)


def build(
    store: TransactionalStore,
    clock: Clock | None = None,
    policy: Policy | None = None,
    telemetry: Any = None,
    evaluator: str = "api",
) -> Services:
    clock = clock or WallClock()
    policy = policy or policy_config.load()
    bus = EventBus()
    plant = SimulatedPlant(store)
    return Services(
        store,
        CommandService(store, clock, policy, publish=bus.publish),
        Queries(store),
        RunService(store, clock, load_fixture_dataset),
        bus,
        policy,
        clock,
        plant,
        AlertService(store, clock, evaluator),
        PlatformStatus(store, clock, plant, telemetry, llm=_llm_chain),
    )


def _llm_chain() -> list[dict[str, Any]]:
    from ops.entrypoints import composition

    return composition.llm_chain()


def objective_for(service: str | None) -> float:
    """SLO objective from config/slo.yaml for verification and burn alerts."""
    services = config_yaml.load("slo").get("services") or {}
    row = services.get(service or "") or next(iter(services.values()), {})
    return float(row.get("objective", 0.999))


def runtime_dir() -> Path:
    return Path(os.environ.get("CHABAGAN_RUNTIME", REPO_ROOT / "runtime"))


def build_worker(
    services: Services,
    owner: str,
    telemetry: Any = None,
    git_root: Path | None = None,
    git: Any = None,
    controller: Any = None,
    **config: Any,
) -> Executor:
    """The worker's executor: plant (out_of_band channel), Git saga (git channel), alerts, stage runner shell.
    `git` / `controller` replace the local bare repo and the simulated controller sync (GitHub + Argo CD)."""
    from ops.adapters.remediation.gitpr import GitRepo
    from ops.entrypoints.pipeline import Pipeline

    cfg = WorkerConfig(owner=owner, objective=objective_for, **config)
    alerts = AlertService(services.store, services.clock, owner)
    executor = Executor(
        services.store,
        services.commands,
        services.clock,
        services.plant,
        alerts,
        telemetry=telemetry,
        config=cfg,
        stages=StageRunner(services.store, services.clock, Pipeline(services).stages()),
    )
    root = git_root or runtime_dir() / "gitops"
    executor.saga = Saga(
        executor,
        git or GitRepo(root),
        review_timeout_minutes=services.policy.approval_timeout_minutes,
        # production worker: one local bare repo per incident (tests inject one shared repo via git_root);
        # a hosted repository (git=...) is one shared desired-state repo
        git_for=None if (git_root or git) else (lambda iid: GitRepo(root / iid)),
        controller=controller,
    )
    return executor


_services: Services | None = None


def get() -> Services:
    global _services
    if _services is None:
        from ops.adapters.settings import load_dotenv

        load_dotenv()  # an exported DATABASE_URL wins; otherwise the gitignored .env supplies it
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
