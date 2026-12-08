"""HTTP driving adapter. Run: uv run uvicorn ops.entrypoints.api:app --port 8001 (INSTANCE_ID=api-1).

Health/readiness, config, a stateless SLO preview, and (routes.py) the durable incident API backed by the shared
PostgreSQL event store. Nothing here keeps process-local state, so api-1 and api-2 are interchangeable (R17).
"""

from __future__ import annotations

import functools
import json
import logging
import os
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import yaml
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse

from ops.adapters import config_store, config_yaml, paths, rules_export
from ops.adapters.fixture import advanced, compact, custom
from ops.adapters.otel import Telemetry
from ops.adapters.settings import load_dotenv
from ops.application import observe
from ops.domain.errors import HTTP_STATUS, DomainError
from ops.entrypoints import bootstrap, insights, integrations, routes
from ops.entrypoints import chat as chat_routes
from ops.entrypoints import scenarios as scenario_routes

load_dotenv()  # before Telemetry reads OTEL_EXPORTER_OTLP_ENDPOINT; an exported value still wins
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


class InFlight:
    """Per-process overload guard (a resource counter, not application state). uvicorn's --limit-concurrency counts
    open connections and then rejects every request; this rejects only the requests above the limit."""

    def __init__(self, limit: int) -> None:
        self.limit, self.current, self._lock = limit, 0, threading.Lock()

    def try_enter(self) -> bool:
        with self._lock:
            if self.current >= self.limit:
                return False
            self.current += 1
            return True

    def leave(self) -> None:
        with self._lock:
            self.current -= 1


IN_FLIGHT = InFlight(int(os.environ.get("API_MAX_IN_FLIGHT", "64")))
_EXEMPT = frozenset({"/healthz", "/readyz"})  # the LB must not eject an instance for being busy


@app.middleware("http")
async def overload_guard(request: Request, call_next):
    if request.url.path in _EXEMPT:
        return await call_next(request)
    if not IN_FLIGHT.try_enter():
        body = DomainError("DEGRADED_DEPENDENCY", "instance busy; retry shortly", f"over {IN_FLIGHT.limit} in flight")
        return JSONResponse(body.body(), status_code=503, headers={"Retry-After": "1"})
    try:
        return await call_next(request)
    finally:
        IN_FLIGHT.leave()


@app.middleware("http")
async def instance_header(request: Request, call_next):
    started = time.perf_counter()
    route = request.url.path
    with TELEMETRY.span(
        f"{request.method} {route}",
        {"http.request.method": request.method, "url.path": route, "request.id": request.headers.get("X-Request-Id")},
    ) as span:
        response = await call_next(request)
        span.set_attribute("http.response.status_code", response.status_code)
    TELEMETRY.record_request(
        route if response.status_code != 404 else "unmatched", response.status_code, time.perf_counter() - started
    )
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


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    """The LB port serves only the API; a browser opening it is sent to the UI."""
    return RedirectResponse(f"http://localhost:{os.environ.get('UI_PORT', '5173')}/")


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
app.include_router(insights.router)
app.include_router(integrations.router)
app.include_router(chat_routes.router)
app.include_router(scenario_routes.router)


CONFIG_EDITORS = ("sre", "platform")  # plan.md §7.4: the roles that tune policy; the agent never edits config


@app.get("/slo")
def slo_config() -> dict:
    """Effective config (latest stored version, else the file baseline) plus its version metadata."""
    cfg, meta = config_store.current()
    return {**cfg, "version": meta}


@app.get("/slo/versions")
def slo_versions() -> dict:
    return {"versions": config_store.history()}


@app.patch("/slo/config")
def patch_slo_config(body: dict, request: Request) -> dict:
    """Validate -> new config version -> previews recompute from the same stored data (D24). Order per §7.2:
    shape, then authorisation, then the write (which fails closed if the store is down)."""
    if not isinstance(body, dict):
        raise DomainError("VALIDATION_ERROR", "body must be a JSON object")
    config_store.apply_patch(config_store.current()[0], {k: v for k, v in body.items()})  # shape/values first
    h = request.headers
    try:  # the same identity check as every other route (a verified token in oidc mode, never a raw header)
        who = routes.demo_actor(
            h.get("X-Demo-User"), h.get("X-Demo-Role"), h.get("X-Demo-Service"), h.get("Authorization")
        )
    except DomainError as exc:
        if exc.code != "FORBIDDEN_ROLE":
            raise
        who = None
    if who is None or who.role not in CONFIG_EDITORS:
        role = who.role if who else "(none)"
        raise DomainError(
            "FORBIDDEN_ROLE",
            f"role {role!r} cannot change SLO config",
            f"Capability 'edit SLO config' is held by: {', '.join(CONFIG_EDITORS)}.",
        )
    return config_store.save(body, who.id)


@app.get("/services")
def services(dataset: str = Query("corrected/A"), fixtures: str = Query("official")) -> dict:
    ctx = compact.load(dataset, paths.fixture_root(fixtures)).doc["context"]
    return {"services": ctx["services"], "edge_path": ctx["edge_path"], "pods": ctx.get("pods", {})}


@app.get("/datasets")
def datasets(fixtures: str = Query("official")) -> dict:
    """Every dataset the fixture adapter can load, and the fixture sets (official + re-seeded) on disk."""
    root = paths.fixture_root(fixtures)
    found = [f"corrected/{p.name[9]}" for p in sorted((root / "corrected").glob("scenario-?.compact.json"))]
    found += [p.name[9] for p in sorted(root.glob("scenario-?.compact.json"))]
    found += [f"advanced/{p.name[9]}" for p in sorted((root / "advanced").glob("scenario-?.json"))]
    found += [f"advanced/variants/{p.stem}" for p in sorted((root / "advanced" / "variants").glob("*.json"))]
    mine = [s for s in custom.listing() if s["kind"] != "invalid"]  # team-authored, outside the fixture sets
    titles = {**_titles(str(root)), **{s["name"]: s["title"] for s in mine}}
    return {
        "fixtures": fixtures,
        "fixture_sets": paths.fixture_sets(),
        "datasets": found + [s["name"] for s in mine],
        "titles": titles,
    }


@functools.lru_cache(maxsize=8)
def _titles(root: str) -> dict[str, str]:
    """Organizer-supplied scenario titles, for the launcher only (display text; never read by decision code)."""
    base, out = Path(root), {}
    files = [(f"corrected/{p.name[9]}", p) for p in (base / "corrected").glob("scenario-?.compact.json")]
    files += [(p.name[9], p) for p in base.glob("scenario-?.compact.json")]
    files += [(f"advanced/{p.name[9]}", p) for p in (base / "advanced").glob("scenario-?.json")]
    files += [(f"advanced/variants/{p.stem}", p) for p in (base / "advanced" / "variants").glob("*.json")]
    for name, p in files:
        try:
            out[name] = str(json.loads(p.read_text(encoding="utf-8")).get("title") or "")
        except (OSError, ValueError):
            out[name] = ""
    return out


@app.get("/preview/slo")
def preview_slo(
    dataset: str = Query("corrected/A"),
    fixtures: str = Query("official"),
    objective: float | None = Query(None, gt=0, lt=1, description="override config objective"),
    disable: Annotated[list[str] | None, Query(description="exclusion ids to switch off (preview)")] = None,
    enable: Annotated[list[str] | None, Query(description="exclusion ids to switch on (preview)")] = None,
) -> dict:
    """Stateless R1 + R3 on a 5-minute fixture: both SLI paths, exclusions + counterfactuals, D7 tiers, budget,
    blast radius, D8 severity and Observe triggers. Overrides are a preview; persisted config is PATCH /slo/config."""
    cfg, meta = config_store.current()
    known = {r.id for r in config_yaml.exclusion_rules(cfg)}
    disable, enable = disable or [], enable or []
    if unknown := sorted((set(disable) | set(enable)) - known):
        raise DomainError(
            "VALIDATION_ERROR",
            f"unknown exclusion id(s): {', '.join(unknown)}",
            f"Known ids: {', '.join(sorted(known))}.",
        )
    out = observe.r1_preview(compact.load(dataset, paths.fixture_root(fixtures)), cfg, objective, disable, enable)
    out["labels"]["config_version"] = meta
    return out


@app.get("/preview/counters")
def preview_counters(dataset: str = Query("advanced/N"), fixtures: str = Query("official")) -> dict:
    """Stateless R8 on 72 h counters: availability (proxy) + latency tiers, routes, merchants, rejections, gaps,
    no-data history, timeline, D8 severity and Observe triggers."""
    cfg, meta = config_store.current()
    out = observe.counters_preview(advanced.load(dataset, paths.fixture_root(fixtures)), cfg)
    out["labels"]["config_version"] = meta
    return out


@app.get("/export/rules", response_class=PlainTextResponse)
def export_rules(kind: str = Query("prometheus", pattern="^(prometheus|openslo)$")) -> str:
    """The effective SLO config as Prometheus rules (Sloth-style names) or OpenSLO v1 YAML."""
    cfg = config_store.current()[0]
    if kind == "openslo":
        return yaml.safe_dump_all(rules_export.openslo(cfg), sort_keys=False, width=200)
    return yaml.safe_dump(rules_export.prometheus_rules(cfg), sort_keys=False, width=200)


@app.get("/evidence-matrix")
def evidence_matrix() -> dict:
    """Manifests written by scripts/evidence.py (plan.md §17). Missing evidence is listed as missing, never passed."""
    runs = []
    for p in sorted(paths.EVIDENCE_DIR.glob("*/manifest.json"), reverse=True):
        try:
            runs.append(json.loads(p.read_text(encoding="utf-8")))
        except ValueError:
            runs.append({"run_id": p.parent.name, "error": "manifest.json is not valid JSON"})
    return {"runs": runs, "directory": str(paths.EVIDENCE_DIR.relative_to(paths.REPO_ROOT))}
