"""Team-authored scenarios over HTTP: clone a scenario (telemetry kept) and rewrite its story (title, description,
change records), or upload a complete scenario file. Validate -> preview -> save, like SLO config: a dry run loads
the document through the same fixture adapters, SLO evaluator and Correlate stage the worker uses, and nothing is
written until the preview passes. Official fixtures are read, never written (AGENTS.md)."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from ops.adapters import config_yaml
from ops.adapters.fixture import advanced, compact, custom, datasets
from ops.application import observe
from ops.application.evidence import assemble_case
from ops.domain import capabilities as cap
from ops.domain.errors import DomainError
from ops.entrypoints import composition
from ops.entrypoints.routes import DemoActor

router = APIRouter()
MAX_CHANGES = 50
CHANGE_KEY = {"part1": "config_revisions", "part2": "change_events"}


def _raw(dataset: str) -> dict[str, Any]:
    return json.loads(datasets.path_for(dataset).read_text(encoding="utf-8"))


@router.get("/scenarios")
def list_scenarios(actor: DemoActor) -> dict:
    cap.require(actor, "read")
    return {"scenarios": custom.listing(), "bases": datasets.available()}


@router.get("/scenarios/template")
def template(actor: DemoActor, dataset: str = Query(min_length=1)) -> dict:
    """The editable story of a base scenario: title, description and change records (telemetry stays as is)."""
    cap.require(actor, "read")
    doc = _raw(dataset)
    kind = custom.kind_of(doc)
    meta = doc.get("custom") or {}
    return {
        "dataset": dataset,
        "kind": kind,
        "title": doc.get("title") or "",
        "description": meta.get("description") or doc.get("notes") or "",
        "changes": doc.get(CHANGE_KEY[kind]) or [],
        "window": doc.get("window"),
    }


class ScenarioBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str = Field(min_length=2, max_length=41)
    title: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    base: str | None = None
    changes: list[dict[str, Any]] | None = None
    doc: dict[str, Any] | None = None  # a complete uploaded scenario instead of a base
    dry_run: bool = True
    overwrite: bool = False


def _build(body: ScenarioBody) -> tuple[dict[str, Any], str]:
    if body.doc is not None:
        doc = dict(body.doc)
    elif body.base:
        doc = _raw(body.base)
    else:
        raise DomainError("VALIDATION_ERROR", "choose a base scenario or upload a scenario file")
    doc.pop("custom", None)
    kind = custom.kind_of(doc)
    doc["title"] = body.title.strip()
    if body.changes is not None:
        if len(body.changes) > MAX_CHANGES:
            raise DomainError("VALIDATION_ERROR", f"at most {MAX_CHANGES} change records")
        changes = [dict(c) for c in body.changes]
        if kind == "part1":  # Part I records are cited by id in evidence: give a missing one a stable id
            for i, c in enumerate(changes, 1):
                c.setdefault("id", f"CFG-U{i:03d}")
        doc[CHANGE_KEY[kind]] = changes
    return doc, kind


def _preview(name: str, doc: dict[str, Any], kind: str) -> dict[str, Any]:
    """Run the document through the real readers, the SLO evaluator and the Correlate stage. Any failure is a
    validation error with its reason: a scenario the pipeline cannot process is never saved."""
    cfg = config_yaml.load("slo")
    try:
        bundle = datasets.bundle_from_doc(doc)
        if kind == "part1":
            ds = compact.from_doc(name, doc)
            res = observe.r1_preview(ds, cfg)
            slo = {
                "requests": len(ds.requests),
                "error_rate": res["slo"]["error_rate"],
                "burn": res["slo"]["burn"],
                "reading": ds.reading,
            }
        else:
            res = observe.counters_preview(advanced.from_doc(name, doc), cfg)
            slo = {"series": len(doc.get("counters") or [])}
        case = assemble_case(bundle, run_id="preview", directory=composition.directory(), tuning=composition.tuning())
    except (KeyError, ValueError, TypeError, IndexError, AttributeError) as exc:
        raise DomainError(
            "VALIDATION_ERROR", "the pipeline cannot process this scenario", f"{type(exc).__name__}: {str(exc)[:300]}"
        ) from exc
    cands = []
    for c in case.candidates[:5]:
        fit = case.fits.get(c.key)
        mech = getattr(fit, "mechanism", None) if fit else None
        cands.append(
            {
                "target": c.target,
                "change_ref": c.change_ref,
                "fit": getattr(fit, "fit", None),
                "mechanism": getattr(mech, "name", None) or (str(mech) if mech else None),
            }
        )
    sev = res.get("severity") or {}
    return {
        "kind": kind,
        "window": {"start": bundle.window_start.isoformat(), "end": bundle.window_end.isoformat()},
        "counts": {
            "metrics": len(bundle.window_metrics) + len(bundle.series),
            "logs": len(bundle.logs),
            "spans": len(bundle.spans),
            "changes": len(bundle.changes),
        },
        "slo": slo,
        "severity": {"level": sev.get("level"), "reason": sev.get("reason")},
        "triggers": len(res.get("triggers") or []),
        "candidates": cands,
    }


@router.post("/scenarios")
def save(body: ScenarioBody, actor: DemoActor) -> dict:
    """dry_run=true (default): validate and preview only. dry_run=false: save as custom/<slug> after the same check."""
    cap.require(actor, "start_run")  # whoever may start replays may author what they replay
    slug = body.slug.strip().lower()
    if not custom.SLUG.match(slug):
        raise DomainError("VALIDATION_ERROR", f"bad scenario name {slug!r}", "a-z, 0-9 and -, 2 to 41 characters.")
    name = f"custom/{slug}"
    doc, kind = _build(body)
    preview = _preview(name, doc, kind)
    if body.dry_run:
        return {"name": name, "saved": False, "preview": preview}
    if custom.path(name) is not None and not body.overwrite:
        raise DomainError("VALIDATION_ERROR", f"{name} already exists", "Pick another name or set overwrite.")
    custom.write(
        slug,
        doc,
        author=actor.id,
        base=body.base if body.doc is None else "upload",
        description=(body.description or "").strip() or None,
    )
    return {"name": name, "saved": True, "preview": preview}


@router.delete("/scenarios/custom/{slug}")
def remove(slug: str, actor: DemoActor) -> dict:
    cap.require(actor, "start_run")
    custom.delete(f"custom/{slug}")
    return {"deleted": f"custom/{slug}"}
