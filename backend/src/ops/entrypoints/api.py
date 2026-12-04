"""HTTP driving adapter. Run: uv run uvicorn ops.entrypoints.api:app --port 8001 (INSTANCE_ID=api-1).

Health/readiness, config, a stateless SLO preview, and (routes.py) the durable incident API backed by the shared
PostgreSQL event store. Nothing here keeps process-local state, so api-1 and api-2 are interchangeable (R17).
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from ops.adapters import config_yaml
from ops.adapters.fixture import compact
from ops.adapters.otel import Telemetry
from ops.domain import slo
from ops.domain.errors import HTTP_STATUS, DomainError
from ops.entrypoints import bootstrap, routes

INSTANCE_ID = os.environ.get("INSTANCE_ID", "api-local")
TELEMETRY = Telemetry("cha-bagan-ops-api", INSTANCE_ID)
WATCHDOG_S = float(os.environ.get("WATCHDOG_INTERVAL_S", "10"))
log = logging.getLogger("ops.api")


def _watchdog(stop: threading.Event) -> None:
    """Dead-man (D19): every API instance checks the worker heartbeat and queue age, so `worker_stall` fires when the
    worker itself is dead. Two instances racing insert one alert row (unique firing index)."""
    while not stop.wait(WATCHDOG_S):
        try:
            bootstrap.get().alerts.watchdog()
        except DomainError as exc:  # store down: readiness already reports it; nothing to decide
            log.warning("watchdog skipped: %s", exc.message)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    stop = threading.Event()
    if os.environ.get("DATABASE_URL") and WATCHDOG_S > 0:
        threading.Thread(target=_watchdog, args=(stop,), name="watchdog", daemon=True).start()
    yield
    stop.set()
    TELEMETRY.shutdown()


app = FastAPI(title="CHA-BAGAN OPS AI", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def instance_header(request: Request, call_next):
    started = time.perf_counter()
    route = request.url.path
    with TELEMETRY.span(f"{request.method} {route}", {"http.request.method": request.method, "url.path": route,
                                                     "request.id": request.headers.get("X-Request-Id")}) as span:
        response = await call_next(request)
        span.set_attribute("http.response.status_code", response.status_code)
    TELEMETRY.record_request(route if response.status_code != 404 else "unmatched", response.status_code,
                             time.perf_counter() - started)
    response.headers["X-Instance-Id"] = INSTANCE_ID
    if request.headers.get("X-Request-Id"):  # the LB forwards it; echo it for end-to-end correlation
        response.headers["X-Request-Id"] = request.headers["X-Request-Id"]
    return response


@app.exception_handler(DomainError)
async def domain_error(_: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(exc.body(), status_code=HTTP_STATUS[exc.code])


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok", "instance": INSTANCE_ID}


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    detail = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors())
    return JSONResponse({"error": "VALIDATION_ERROR", "message": "invalid request fields", "detail": detail}, 422)


@app.get("/readyz")
def readyz() -> JSONResponse:
    """Ready only when the shared store answers and every migration is applied (R17). LLM or telemetry loss does not
    remove an instance from the load balancer; it is reported as degraded on /platform/status instead."""
    try:
        state = bootstrap.get().store.ready()
    except DomainError as exc:
        return JSONResponse({"ready": False, "instance": INSTANCE_ID, "reason": exc.message}, 503)
    return JSONResponse({**state, "instance": INSTANCE_ID}, 200 if state["ready"] else 503)


app.include_router(routes.router)


@app.get("/slo")
def slo_config() -> dict:
    return config_yaml.load("slo")


@app.get("/services")
def services(dataset: str = Query("corrected/A")) -> dict:
    ctx = compact.load(dataset).doc["context"]
    return {"services": ctx["services"], "edge_path": ctx["edge_path"]}


@app.get("/preview/slo")
def preview_slo(
    dataset: str = Query("corrected/A"),
    objective: float | None = Query(None, gt=0, lt=1, description="override config objective"),
) -> dict:
    """Stateless R1 computation on a fixture: SLI, per-exclusion counts + counterfactuals, D7 tiers, budget."""
    cfg = config_yaml.load("slo")
    ds = compact.load(dataset)
    obj = objective if objective is not None else float(cfg["services"]["payments-api"]["objective"])
    window_days = int(cfg["services"]["payments-api"]["window_days"])
    result = slo.evaluate(ds.requests, config_yaml.exclusion_rules(cfg), obj, ds.edge_services)
    data_min = ds.data_minutes
    tiers = slo.evaluate_tiers(
        {data_min: result.burn} if result.burn is not None else {}, data_min, result.burn, config_yaml.ladder(cfg)
    )
    eligible_per_s = result.eligible / (data_min * 60) if data_min else 0
    bud = slo.budget(result.eligible_errors, obj, eligible_per_s * window_days * 86400, window_days, estimated=True)
    return {
        "dataset": dataset,
        "window": {"start": ds.window_start.isoformat(), "end": ds.window_end.isoformat()},
        "slo": asdict(result),
        "tiers": [asdict(t) for t in tiers],
        "budget": asdict(bud),
        "labels": {
            "provenance": "fixture",
            "persisted": False,
            "assumptions": [
                "long windows beyond the data use clean-prior and sustained projections (D7)",
                "30-day budget population projected from the observed eligible rate (estimated)",
            ],
        },
    }
