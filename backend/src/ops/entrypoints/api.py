"""HTTP driving adapter. Run: uv run uvicorn ops.entrypoints.api:app --port 8001 (INSTANCE_ID=api-1).

Base app scope: health/readiness, config, and a stateless SLO preview computed from fixture files.
Incidents, commands and history arrive with stream 3 (event store) — nothing here keeps process-local state.
"""

from __future__ import annotations

import json
import os
from typing import Annotated

import yaml
from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from ops.adapters import config_store, config_yaml, paths, rules_export
from ops.adapters.fixture import advanced, compact
from ops.application import observe
from ops.domain.errors import HTTP_STATUS, DomainError

INSTANCE_ID = os.environ.get("INSTANCE_ID", "api-local")
app = FastAPI(title="CHA-BAGAN OPS AI", version="0.1.0")


@app.middleware("http")
async def instance_header(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Instance-Id"] = INSTANCE_ID
    return response


@app.exception_handler(DomainError)
async def domain_error(_: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(exc.body(), status_code=HTTP_STATUS[exc.code])


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok", "instance": INSTANCE_ID}


@app.get("/readyz")
def readyz() -> JSONResponse:
    """Ready only when the shared store answers (R17: readiness reflects dependency state)."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        return JSONResponse({"ready": False, "instance": INSTANCE_ID, "reason": "DATABASE_URL not set"}, 503)
    import psycopg

    try:
        with psycopg.connect(url, connect_timeout=1) as conn:
            conn.execute("SELECT 1")
    except (psycopg.Error, OSError) as exc:  # DB unreachable = not ready; detail goes to /platform/status later
        return JSONResponse({"ready": False, "instance": INSTANCE_ID, "reason": type(exc).__name__}, 503)
    return JSONResponse({"ready": True, "instance": INSTANCE_ID})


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
    role = request.headers.get("X-Demo-Role", "")
    if role not in CONFIG_EDITORS:
        raise DomainError(
            "FORBIDDEN_ROLE",
            f"role {role or '(none)'!r} cannot change SLO config",
            f"Capability 'edit SLO config' is held by: {', '.join(CONFIG_EDITORS)}.",
        )
    actor = request.headers.get("X-Demo-User") or f"demo-{role}"
    return config_store.save(body, actor)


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
    return {"fixtures": fixtures, "fixture_sets": paths.fixture_sets(), "datasets": found}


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
