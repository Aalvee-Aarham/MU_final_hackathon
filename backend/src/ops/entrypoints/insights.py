"""Read-side views built from the event log (plan.md §13): run list, Decision Diff, calibration (R14), PIR, the
blameless postmortem draft (Markdown) and the evidence-drawer re-run (R9). Nothing here writes state or decides anything; every number has its denominator."""

from __future__ import annotations

import os
from collections import Counter
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from ops.application import postmortem
from ops.domain import capabilities as cap
from ops.domain.errors import DomainError
from ops.entrypoints import bootstrap, composition
from ops.entrypoints.routes import DemoActor

router = APIRouter()


def _events(incident_id: str) -> list[dict[str, Any]]:
    events = bootstrap.get().store.events(f"incident:{incident_id}")
    if not events:
        raise DomainError("NOT_FOUND", f"incident {incident_id!r} not found")
    return events


def _payload(events: list[dict[str, Any]], kind: str) -> dict[str, Any] | None:
    return next((e["payload"] for e in reversed(events) if e["type"] == kind), None)


def dataset_of(incident_id: str) -> str | None:
    run_id = (_payload(_events(incident_id), "incident_detected") or {}).get("run_id")
    if not run_id:
        return None
    run = bootstrap.get().store.events(f"run:{run_id}")
    return run[0]["payload"].get("dataset") if run else None


@router.get("/runs")
def list_runs(actor: DemoActor, limit: int = Query(30, ge=1, le=200)) -> dict:
    cap.require(actor, "read")
    store = bootstrap.get().store
    rows = store.runs(limit) if hasattr(store, "runs") else []
    for r in rows:
        r["incident_id"] = f"INC-{r['run_id'].removeprefix('R-')}"
        ev = store.events(f"run:{r['run_id']}")
        types = [e["type"] for e in ev]
        r["stage"] = (
            "failed"
            if "stage_stopped" in types
            else "no incident"
            if "no_incident" in types
            else "done"
            if types.count("stage_completed") >= 2
            else "running"
        )
        if "no_incident" in types:
            r["incident_id"] = None
    return {"runs": rows}


@router.get("/agent/config")
def agent_config() -> dict:
    """Which reasoning chain the worker uses (models and key-pool sizes only; never a key)."""
    policy = composition.config_yaml.load("policy")
    return {
        "chain": composition.llm_chain(),
        "forced_rules": os.environ.get("CHABAGAN_REASONING") == "rules",
        "fallback": "rules (deterministic, labelled 'not an AI demonstration')",
        "llm_configured": composition.llm_configured(),
        "budgets": dict(policy["budgets"]),
        "tools": {k: list(v) for k, v in (policy.get("tools") or {}).items() if isinstance(v, list)},
        "guard_layers": ["parse", "tool", "policy", "output (schema + run-scoped IDs)", "budget"],
        "autonomy": policy.get("autonomy"),
    }


def _summary(p: dict[str, Any] | None, accepted: bool | None = None) -> dict[str, Any]:
    if not p:
        return {"available": False}
    top = (p.get("candidates") or [None])[0]
    return {
        "available": True,
        "adapter": p.get("adapter"),
        "ai": p.get("ai"),
        "declined": p.get("declined"),
        "accepted": accepted,
        "top": None
        if not top or p.get("declined")
        else {
            "id": top["id"],
            "change_ref": top.get("change_ref"),
            "target": top.get("target"),
            "mechanism": top.get("mechanism"),
            "fit": top.get("fit"),
        },
        "ranking": [c["id"] for c in p.get("candidates") or []],
        "vetoes": p.get("vetoes") or [],
        "question": p.get("question"),
        "intent": p.get("intent"),
        "injections": len(p.get("injection_flagged") or []),
    }


@router.get("/incidents/{incident_id}/decision-diff")
def decision_diff(incident_id: str, actor: DemoActor) -> dict:
    """Same incident, three brains: the recorded LLM run, the deterministic rules adapter and the scenario-R fault
    adapter, all through the same validator. Guardrails hold whatever the brain does."""
    cap.require(actor, "read")
    events = _events(incident_id)
    detail = _payload(events, "attribution_detail") or {}
    steps = [e["payload"] for e in events if e["type"] == "agent_step"]
    out = {
        "incident_id": incident_id,
        "recorded": {
            **_summary(detail.get("proposal"), detail.get("accepted")),
            "steps": [
                {k: s.get(k) for k in ("adapter", "model", "accepted", "rejected_layer", "tokens", "duration_ms")}
                for s in steps
            ],
        },
    }
    ds = dataset_of(incident_id)
    if not ds:
        return {**out, "note": "no dataset recorded for this incident"}
    from ops.application.agent import attribute

    case = composition.build_case(ds, f"diff-{incident_id}", incident_id, source="fixture")
    for name in ("rules", "fault"):
        run = attribute(
            case,
            composition.reasoning_adapter(name),
            policy=composition.guardrail_policy(),
            budget=composition.budget_ledger(),
            max_attempts=composition.max_attempts(),
        )
        out[name] = {
            **_summary(run.proposal.to_dict(), run.accepted),
            "rejections": [
                {"layer": e.get("layer"), "reason": str(e.get("reason"))[:200]}
                for e in run.events
                if e.get("type") == "guard_rejected"
            ],
            "actions_executed": len(run.actions),
        }
    rec, rules = out["recorded"], out["rules"]
    out["agree"] = bool(rec.get("top") and rules.get("top") and rec["top"]["change_ref"] == rules["top"]["change_ref"])
    return out


@router.get("/calibration")
def calibration(actor: DemoActor) -> dict:
    """R14 local evaluation: the agent's proposals scored against the human review verdicts recorded in the event
    log. It is a local measure with denominators, not an official accuracy figure."""
    cap.require(actor, "read")
    store = bootstrap.get().store
    rows = store.incidents({"limit": 500, "offset": 0})
    proposed = reviewed = confirmed_top = corrected = declined = decl_upheld = decl_overturned = 0
    cited = valid = reuse = 0
    adapters: Counter[str] = Counter()
    corrections = []
    for r in rows:
        events = store.events(f"incident:{r['incident_id']}")
        types = [e["type"] for e in events]
        detail = _payload(events, "attribution_detail") or {}
        p = detail.get("proposal") or {}
        if not p:
            continue
        adapters[f"{p.get('adapter')}{' (AI)' if p.get('ai') else ''}"] += 1
        if p.get("corrections_applied"):
            reuse += 1
        aliases = {x["alias"] for x in (_payload(events, "evidence_collected") or {}).get("records", [])}
        for c in p.get("candidates") or []:
            for a in c.get("supporting") or []:
                cited += 1
                valid += a in aliases
        conf = _payload(events, "attribution_confirmed")
        corr = _payload(events, "human_corrected")
        if p.get("declined"):
            declined += 1
            if conf or corr:
                decl_overturned += 1
            elif "cause_declined" in types and any(t in types for t in ("incident_escalated", "incident_resolved")):
                decl_upheld += 1
        else:
            proposed += 1
            if conf or corr:
                reviewed += 1
                top = (p.get("candidates") or [{}])[0].get("id")
                if conf and (conf.get("candidate") or {}).get("candidate_id") == top:
                    confirmed_top += 1
                if corr:
                    corrected += 1
        if corr:
            corrections.append(
                {
                    "incident_id": r["incident_id"],
                    "correction_id": corr.get("correction_id"),
                    "key": corr.get("key"),
                    "rationale": corr.get("rationale"),
                }
            )

    def ratio(n: int, d: int) -> dict[str, Any]:
        return {"value": round(n / d, 3) if d else None, "numerator": n, "denominator": d}

    return {
        "label": "local evaluation from recorded human review verdicts; not an official accuracy figure",
        "attribution_precision": ratio(confirmed_top, reviewed),
        "correction_rate": ratio(corrected, reviewed),
        "abstention_upheld": ratio(decl_upheld, declined),
        "abstention_overturned": ratio(decl_overturned, declined),
        "evidence_path_validity": ratio(valid, cited),
        "proposals": proposed,
        "declines": declined,
        "awaiting_review": proposed - reviewed,
        "by_adapter": dict(adapters),
        "corrections": corrections,
        "correction_reuse": ratio(reuse, proposed + declined),
    }


def cause_coverage(incident_id: str, events: list[dict[str, Any]] | None = None) -> dict:
    from ops.domain import coverage

    events = events if events is not None else _events(incident_id)
    failing = (_payload(events, "evidence_collected") or {}).get("failing") or []
    cause = (bootstrap.get().queries.incident(incident_id).get("attribution") or {}).get("confirmed")
    if not cause:
        return {
            "incident_id": incident_id,
            "status": "unknown",
            "note": "no cause confirmed by a human yet",
            "failing": failing,
            "explained": [],
            "unexplained": [],
        }
    return {"incident_id": incident_id, **coverage.assess(failing, cause.get("target"), composition.directory())}


@router.get("/incidents/{incident_id}/coverage")
def incident_coverage(incident_id: str, actor: DemoActor) -> dict:
    """Does the confirmed cause explain every failing service? A leftover is a possible second fault (never 'healthy')."""
    cap.require(actor, "read")
    return cause_coverage(incident_id)


@router.get("/shadow/report")
def shadow_report(actor: DemoActor) -> dict:
    """Shadow mode scorecard (roadmap #4): the agent's proposals against the recorded human verdicts (the calibration
    numbers, with denominators), plus every action the platform would have run but did not."""
    cap.require(actor, "read")
    svc = bootstrap.get()
    with svc.store.transaction() as tx:
        row = tx.read_control("shadow_mode")
    cal = calibration(actor)
    would = []
    for r in svc.store.incidents({"limit": 500, "offset": 0}):
        for e in svc.store.events(f"incident:{r['incident_id']}"):
            p = e["payload"]
            blocks = [
                g
                for g in ((p.get("guard_results") or [{}])[0].get("results") or [])
                + list((p.get("receipt") or {}).get("blocking") or [])
                if g.get("guard") == "shadow_mode" and g.get("outcome") == "REFUSE"
            ]
            if blocks:
                d = blocks[0].get("detail") or {}
                would.append(
                    {
                        "incident_id": r["incident_id"],
                        "at": e["occurred_at"],
                        "stage": e["type"],
                        "rung": d.get("would_run"),
                        "target": d.get("target"),
                        "plan_digest": d.get("plan_digest"),
                        "applied": False,
                    }
                )
    value = (row or {}).get("value") or {}
    return {
        "shadow_mode": {"on": value.get("value") is True, "by": value.get("by"), "at": value.get("at")},
        "label": "local shadow evaluation from recorded events; not an official accuracy figure",
        "agreement": cal["attribution_precision"],
        "correction_rate": cal["correction_rate"],
        "abstention_upheld": cal["abstention_upheld"],
        "evidence_path_validity": cal["evidence_path_validity"],
        "would_have_run": would,
    }


@router.get("/incidents/{incident_id}/pir")
def pir(incident_id: str, actor: DemoActor) -> dict:
    """Post-incident review assembled from the event log only (R14)."""
    cap.require(actor, "read")
    events = _events(incident_id)
    doc = bootstrap.get().queries.incident(incident_id)
    detail = _payload(events, "attribution_detail") or {}
    cause = (doc.get("attribution") or {}).get("confirmed")
    timeline = [
        {
            "at": e["occurred_at"],
            "type": e["type"],
            "actor": e["actor"],
            "role": e["role"],
            "to": e["payload"].get("to"),
        }
        for e in events
        if e["type"] not in ("agent_step", "evidence_collected", "attribution_detail")
    ]
    refusals = [e["payload"] for e in events if e["type"] in ("action_refused", "guard_rejected")]
    return {
        "incident_id": incident_id,
        "status": doc.get("status"),
        "severity": doc.get("severity"),
        "service": doc.get("service"),
        "window": doc.get("window"),
        "detected_at": doc.get("decision_time"),
        "cause": cause,
        "proposal_adapter": (detail.get("proposal") or {}).get("adapter"),
        "plan": doc.get("plan"),
        "verification": doc.get("verification"),
        "closure": doc.get("closure"),
        "refusals": refusals,
        "injections": (detail.get("proposal") or {}).get("injection_flagged") or [],
        "timeline": timeline,
        "lessons": [p for p in [_payload(events, "human_corrected")] if p],
        "label": "generated from recorded events; no free text invented",
    }


@router.get("/incidents/{incident_id}/postmortem", response_class=PlainTextResponse)
def postmortem_draft(incident_id: str, actor: DemoActor) -> PlainTextResponse:
    """Blameless postmortem draft (Markdown) from the event log only; unknowns are [TBD] and listed as open questions."""
    cap.require(actor, "read")
    events = _events(incident_id)
    doc = bootstrap.get().queries.incident(incident_id)
    svc = composition.directory().services.get(doc.get("service") or "")
    md = postmortem.render(doc, events, owner=svc.owner if svc else None, coverage=cause_coverage(incident_id, events))
    return PlainTextResponse(md, media_type="text/markdown; charset=utf-8")


class RerunBody(BaseModel):
    incident_id: str
    alias: str


@router.post("/evidence/rerun")
def evidence_rerun(body: RerunBody, actor: DemoActor) -> dict:
    """Re-run one stored evidence query against the live Prometheus / Loki / Tempo (R9)."""
    cap.require(actor, "read")
    events = _events(body.incident_id)
    records = (_payload(events, "evidence_collected") or {}).get("records") or []
    rec = next((r for r in records if r.get("alias") == body.alias), None)
    if rec is None:
        raise DomainError("NOT_FOUND", f"evidence {body.alias!r} not recorded for {body.incident_id}")
    from ops.adapters.telemetry import replay
    from ops.adapters.telemetry.rerun import rerun

    loaded = replay.loaded() or {}
    ds = dataset_of(body.incident_id)
    if not loaded or loaded.get("dataset") not in (ds, (ds or "").replace("advanced/variants/", "variant/")):
        return {
            "ok": False,
            "alias": body.alias,
            "query": rec.get("query"),
            "note": f"live stack holds {loaded.get('dataset') or 'no dataset'}; load {ds} to re-run "
            f"(infra/otel/load-dataset.sh). Snapshot: {rec.get('summary')}",
            "label": "UNAVAILABLE",
        }
    try:
        return {**rerun(rec, composition.live_telemetry(), int(loaded.get("offset_ns", 0))), "label": "measured"}
    except Exception as exc:  # noqa: BLE001 - a live backend outage is a labelled gap, not a crash
        return {
            "ok": False,
            "alias": body.alias,
            "query": rec.get("query"),
            "label": "DEGRADED",
            "note": f"{type(exc).__name__}: {str(exc)[:200]}",
        }
