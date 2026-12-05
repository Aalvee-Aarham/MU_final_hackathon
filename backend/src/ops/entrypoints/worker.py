"""Worker process (R5, R17): a separate process that claims outbox rows with a lease and performs the effects.

Run:  DATABASE_URL=... INSTANCE_ID=worker-1 uv run python -m ops.entrypoints.worker
      uv run python -m ops.entrypoints.worker --drain     handle every ready row once, then exit (scripts, drills)

- Heartbeat `heartbeats(component='worker')` every 5 s; the API watchdog fires `worker_stall` when it goes stale.
- Simulated plant exporter on 127.0.0.1:9464/metrics (PLANT_EXPORTER_PORT, 0 disables) for the Collector.
- Drill flags (reference idea X3) from runtime/plant-flags.json, e.g. {"payout_failure": 0.1}; they drive the plant
  only, never fixtures or decisions.
- SIGTERM/SIGINT stop after the current row; a row in flight keeps its lease and is reclaimed if the process dies.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import threading
import time
from typing import Any

from ops.adapters.otel import Telemetry, configure_logging
from ops.adapters.remediation.plant import exporter
from ops.adapters.settings import load_dotenv
from ops.domain.errors import DomainError
from ops.entrypoints import bootstrap

log = logging.getLogger("ops.worker")
HEARTBEAT_S, IDLE_S = 5.0, 0.5


def _flags() -> dict[str, Any]:
    path = bootstrap.runtime_dir() / "plant-flags.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log.warning("ignoring unreadable plant flags", extra={"fields": {"error": str(exc)}})
        return {}
    return {k: v for k, v in data.items() if isinstance(v, int | float) and 0 <= v <= 1}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ops-worker")
    ap.add_argument("--drain", action="store_true", help="handle every ready row once, then exit")
    args = ap.parse_args(argv)
    configure_logging(os.environ.get("LOG_LEVEL", "INFO"))
    load_dotenv()  # before Telemetry reads OTEL_EXPORTER_OTLP_ENDPOINT; an exported value still wins
    owner = os.environ.get("INSTANCE_ID", "worker-1")
    telemetry = Telemetry("cha-bagan-ops-worker", owner)
    try:
        services = bootstrap.get()
    except DomainError as exc:
        log.error("worker cannot start: %s", exc.message, extra={"fields": {"detail": exc.detail}})
        return 3
    from ops.entrypoints import composition

    git, controller = composition.gitops()
    executor = bootstrap.build_worker(services, owner, telemetry, git=git, controller=controller)
    if args.drain:
        executor.beat()
        handled = executor.drain()
        print(json.dumps({"handled": handled}, default=str))
        return 0
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    port = int(os.environ.get("PLANT_EXPORTER_PORT", "9464"))
    server = None
    if port:

        def states() -> list[dict[str, Any]]:
            rows = services.store.incidents({"limit": 50})
            return [s for s in (services.plant.snapshot(r["incident_id"]) for r in rows) if s]

        server = exporter.serve(states, port=port)
    log.info("worker started", extra={"fields": {"instance": owner, "exporter_port": port}})
    last_beat = 0.0
    while not stop.is_set():
        try:
            now = time.monotonic()
            if now - last_beat >= HEARTBEAT_S:
                executor.beat()
                flags = _flags()
                for r in services.store.incidents({"limit": 50}):
                    if r["status"] in ("EXECUTING", "VERIFYING"):
                        services.plant.set_flags(r["incident_id"], flags)
                last_beat = now
            if executor.run_once() is None:
                stop.wait(IDLE_S)
        except DomainError as exc:  # store down: nothing is decided or applied; back off and retry
            log.warning("worker degraded: %s", exc.message, extra={"fields": {"code": exc.code}})
            stop.wait(2.0)
    if server is not None:
        server.shutdown()
    telemetry.shutdown()
    log.info("worker stopped", extra={"fields": {"instance": owner}})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
