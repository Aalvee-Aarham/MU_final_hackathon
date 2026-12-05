"""Stage bodies for the worker's StageRunner (plan.md §5.4): Observe -> Correlate/Attribute -> incident.

This is composition-root glue. It turns one replay run into commands through `CommandService.dispatch`, so every
validation, capability and lifecycle rule still applies: the system opens the incident, the agent only *proposes*
an attribution, and a human confirms it before anything is planned or executed (R2, R4, R15). Nothing here knows
scenario letters, record IDs or expected answers (D20): the dataset name only selects the input file.
"""

from __future__ import annotations

import logging
import os
import uuid
from collections.abc import Mapping
from typing import Any

from ops.adapters import config_yaml
from ops.adapters.fixture import advanced, compact, datasets
from ops.application import observe
from ops.application.investigate import investigate
from ops.domain.capabilities import Actor
from ops.domain.facts import PRINCIPAL_KINDS
from ops.entrypoints import composition

log = logging.getLogger("ops.pipeline")
SYSTEM = Actor("observe-stage", "system")
AGENT = Actor("agent", "agent")
_SEVERITIES = ("SEV-1", "SEV-2", "SEV-3")
_CONTEXT_KEYS = ("controllers", "sync_windows", "declared_emergency_pattern", "mesh_mode", "protocol")
# agent events the command layer records itself (cause_attributed / cause_declined come from propose_attribution)
_COMMAND_OWNED = {"cause_attributed", "cause_declined"}


def edge_population(res: Mapping[str, Any]) -> dict[str, Any] | None:
    """Recent calls on the failing edge, from the 72 h counters, in the shape of `run_stats` so the simulated plant can
    calibrate demand for Part II (which has no request rows). Served edge requests in the recent window plus the
    client-side rejections to the dependency over the same minutes; without rejections, the served population alone.
    The SLO never uses this number (the rejections stay "shown, not added" there); it only seeds the labelled plant
    model. None when there is no served population to form it from."""
    rej = [r for r in res.get("rejections") or [] if r.get("recent")]
    minutes = int(rej[0].get("recent_minutes") or 5) if rej else 5
    window = ((res.get("availability") or {}).get("windows") or {}).get(f"{minutes}m") or {}
    if not window.get("total"):
        return None
    if not rej:  # no client-side rejections: the served edge population alone (its own 5xx), labelled as such
        return {
            "total": int(window["total"]),
            "errors": int(window["total"]) - int(window.get("good") or 0),
            "max_attempt": 1,
            "seconds": minutes * 60.0,
            "source": f"counters_72h: last {minutes} min served edge population (no client-side rejections)",
            "assumption": "availability only; latency is not modelled by the plant",
        }
    errors = sum(int(r["recent"]) for r in rej)
    return {
        "total": int(window["total"]) + errors,
        "errors": errors,
        "max_attempt": 1,
        "seconds": minutes * 60.0,
        "source": f"counters_72h proxy: last {minutes} min served edge requests + client-side rejections to the dependency",
        "assumption": "one dependency call per served edge request; retries unknown, taken as none",
    }


def _observe(dataset: str) -> dict[str, Any]:
    """R1/R3/R8 numbers for the dataset (Stream 1). Part I uses request rows; Part II the 72 h counters."""
    cfg = config_yaml.load("slo")
    try:
        if datasets.is_counters(dataset):
            name = (
                "advanced/variants/" + dataset.removeprefix("variant/") if dataset.startswith("variant/") else dataset
            )
            res = observe.counters_preview(advanced.load(name), cfg)
            summary = {"kind": "counters_72h", "edge_population": edge_population(res)}
        else:
            res = observe.r1_preview(compact.load(dataset), cfg)
            s = res["slo"]
            summary = {
                "kind": "request_sli",
                "eligible_errors": s["eligible_errors"],
                "eligible": s["eligible"],
                "error_rate": s["error_rate"],
                "burn": s["burn"],
                "tiers": [{"tier": t["tier"], "decision": t["decision"]} for t in res["tiers"]],
            }
    except Exception as exc:  # noqa: BLE001 - a dataset shape the evaluator does not cover is a labelled gap
        return {
            "available": False,
            "reason": f"{type(exc).__name__}: {str(exc)[:200]}",
            "triggers": [],
            "severity": None,
        }
    return {
        "available": True,
        "severity": res["severity"],
        "triggers": res["triggers"],
        "signals": res["signals"],
        "summary": summary,
        "blast": res.get("blast"),
    }


def _principal_kind(kind: str | None) -> str:
    return kind if kind in PRINCIPAL_KINDS else "unknown"


def _split_target(target: str | None) -> tuple[str | None, str | None]:
    if not target or "/" not in target:
        return None, target
    kind, _, name = target.partition("/")
    return kind, name


def candidate_fact(
    case: Any, row: dict[str, Any], ruled_out: list[str], scope: dict[str, int | None]
) -> dict[str, Any]:
    """Map one proposal row (Stream 2) onto the facts.Candidate shape the planner and guards read (Stream 3).
    Display fields (fit, timing, reasons, field_fits ...) ride along unchanged for the UI."""
    c = next(x for x in case.candidates if case.candidate_alias[x.key] == row["id"])
    kind, name = _split_target(c.target)
    target = {"kind": kind, "name": name, "repository": c.repo, "path": c.path}

    def iso(d: Any) -> str | None:
        return d.isoformat() if d else None

    changes = [
        {
            "target": target,
            "field": f.path,
            "previous": f.before,
            "current": f.after,
            "commit": c.change_ref,
            "principal": c.author,
            "principal_kind": _principal_kind(c.principal_kind),
            "committed_at": iso(c.committed_at or c.effective_at),
            "merged_at": iso(c.merged_at),
            "synced_at": iso(c.synced_at),
            "message": c.message or "",
            "change_record": c.change_record,
            "is_emergency": c.is_emergency,
            "source": c.source,
        }
        for f in c.fields
    ]
    # The configuration actually in force at decision time: a later change to the same object and field (a revert
    # already synced, for example) wins over the cause's own "after" value. The plant calibrates on this, so a cause
    # that was already removed while the symptom persisted is modelled as such, not "fixed" by a second revert.
    at_decision = {f.path: f.after for f in c.fields}
    when = c.committed_at or c.effective_at
    later = sorted(
        (
            x
            for x in case.candidates
            if x is not c
            and (x.repo, x.path, x.target) == (c.repo, c.path, c.target)
            and (x.committed_at or x.effective_at)
            and when
            and when < (x.committed_at or x.effective_at) <= case.decision_time
        ),
        key=lambda x: x.committed_at or x.effective_at,
    )
    for x in later:
        for f in x.fields:
            if f.path in at_decision:
                at_decision[f.path] = f.after
    return {
        **row,
        "config_at_decision": at_decision,
        "candidate_id": row["id"],
        "mechanism": row.get("mechanism") or "unknown",
        "target": target,
        "target_label": c.target,
        "changes": changes,
        "evidence_refs": list(dict.fromkeys(list(row.get("supporting") or []) + list(c.evidence))),
        "ruled_out": ruled_out,
        "blast_scope": scope,
    }


def _evidence_records(case: Any) -> list[dict[str, Any]]:
    out = []
    for r in case.scope.evidence.records():
        d = r.public()
        raw = d.pop("raw", None)
        d["raw_preview"] = str(raw)[:600] if raw is not None else None  # full raw stays in the source; re-run the query
        d["rerun"] = getattr(r, "rerun", None)
        out.append(d)
    return out


class Pipeline:
    def __init__(self, services: Any) -> None:
        self.services = services

    def stages(self) -> list[tuple[str, Any]]:
        return [("observe", self.observe_stage), ("attribute", self.attribute_stage)]

    def _append(self, stream: str, events: list[dict[str, Any]]) -> None:
        if not events:
            return
        now = self.services.clock.now().isoformat()
        rows = [
            {
                "event_id": str(uuid.uuid4()),
                "type": e.pop("type"),
                "actor": e.pop("_actor", "agent"),
                "role": e.pop("_role", "agent"),
                "occurred_at": now,
                "payload": e,
            }
            for e in events
        ]
        with self.services.store.transaction() as tx:
            tx.append(stream, tx.version(stream), rows)

    # ---- stages ------------------------------------------------------------------------------------------------

    def observe_stage(self, ctx: dict[str, Any]) -> dict[str, Any]:
        obs = _observe(ctx["dataset"])
        self._append(
            f"run:{ctx['run_id']}",
            [
                {
                    "type": "indicator_computed",
                    "_actor": "worker",
                    "_role": "system",
                    **{k: obs.get(k) for k in ("available", "reason", "severity", "triggers", "summary")},
                }
            ],
        )
        return {"observe": obs}

    def _kill_switch(self) -> bool:
        return _kill_switch_on(self.services.store)

    def attribute_stage(self, ctx: dict[str, Any]) -> dict[str, Any]:
        run_id, dataset, obs = ctx["run_id"], ctx["dataset"], ctx["observe"]
        incident_id = f"INC-{run_id.removeprefix('R-')}"  # deterministic: a re-claimed run inspects, never re-opens
        existing = self.services.store.incident(incident_id)
        if existing and existing["status"] != "DETECTED":
            return {"incident_id": incident_id, "skipped": "already attributed by an earlier attempt"}
        case = composition.build_case(dataset, run_id, incident_id, source="fixture")
        if not obs["triggers"] and not case.findings:
            self._append(
                f"run:{run_id}",
                [
                    {
                        "type": "no_incident",
                        "_actor": "worker",
                        "_role": "system",
                        "reason": "no SLO trigger and no failure signal in the window",
                    }
                ],
            )
            return {"incident_id": None}
        context = case.context or {}
        sev = (obs.get("severity") or {}).get("level")
        service = (
            next((t["service"] for t in obs["triggers"]), None)
            or (case.findings[0].caller if case.findings else None)
            or "payments-api"
        )
        cmds = self.services.commands
        if not existing:
            cmds.dispatch(
                {
                    "type": "open_incident",
                    "incident_id": incident_id,
                    "service": service,
                    "severity": sev if sev in _SEVERITIES else None,
                    "window": {"start": case.window[0].isoformat(), "end": case.window[1].isoformat()},
                    "decision_time": case.decision_time.isoformat(),
                    "context": {k: context[k] for k in _CONTEXT_KEYS if k in context},
                    "run_id": run_id,
                    "idempotency_key": f"open:{run_id}",
                },
                SYSTEM,
            )

        reasoning, fallback = _reasoners()
        corrections = _corrections(self.services.store)
        # R15: bounded triage (read-only tools) -> attributor -> verifier; the kill switch is read from the DB
        # before every step and polled during a model call (an in-flight call is cancelled)
        run = investigate(
            case,
            reasoning,
            policy=composition.guardrail_policy(),
            budget=composition.budget_ledger(),
            fallback=fallback,
            corrections=corrections,
            max_attempts=composition.max_attempts(),
            kill_switch=self._kill_switch,
            external=composition.mcp_tools(),
        )
        p = run.proposal
        stream = f"incident:{incident_id}"
        self._append(
            stream,
            [
                {
                    "type": "evidence_collected",
                    "_actor": "worker",
                    "_role": "system",
                    "dataset": dataset,
                    "records": _evidence_records(case),
                    "sources_searched": dict(case.sources_searched),
                    "findings": p.findings,
                    "onset": case.onset.isoformat() if case.onset else None,
                    "observe": {k: obs.get(k) for k in ("available", "reason", "severity", "summary", "signals")},
                    # where failures were seen (Part I blast + correlated failing edges): the input to cause coverage
                    "failing": sorted(
                        set((obs.get("blast") or {}).get("failure_observed_at") or [])
                        | {s for f in case.findings for s in (f.caller, f.callee) if s}
                    ),
                },
                *[dict(e) for e in run.events if e.get("type") not in _COMMAND_OWNED],
                {
                    "type": "attribution_detail",
                    "proposal": p.to_dict(),
                    "accepted": run.accepted,
                    "fallback_used": run.fallback_used,
                    "context_digest": run.context_digest,
                    "context_corrections": run.context_corrections,
                },
            ],
        )
        edges = {(f.caller, f.callee) for f in case.findings}
        scope = {"routes": max(1, len(edges)), "services": 1}
        ruled = [f"{r['id']} {r.get('change_ref') or ''}: {r['reason']}" for r in p.ruled_out] or [
            "no other candidate in the change window"
        ]
        facts_rows = [candidate_fact(case, row, ruled, scope) for row in p.candidates if row.get("fields")]
        if p.declined:
            cmds.dispatch(
                {
                    "type": "propose_attribution",
                    "incident_id": incident_id,
                    "decision": "decline",
                    "reason": p.question,
                    "missing": p.missing,
                    "candidates": facts_rows,
                    "idempotency_key": f"attr:{run_id}",
                },
                AGENT,
            )
        else:
            cmds.dispatch(
                {
                    "type": "propose_attribution",
                    "incident_id": incident_id,
                    "decision": "propose",
                    "candidates": facts_rows,
                    "idempotency_key": f"attr:{run_id}",
                },
                AGENT,
            )
        return {"incident_id": incident_id}


def _kill_switch_on(store: Any) -> bool:
    try:
        with store.transaction() as tx:
            row = tx.read_control("kill_switch")
    except Exception:
        log.exception("kill switch unreadable; treating it as on")
        return True
    return bool(((row or {}).get("value") or {}).get("on"))


def _reasoners() -> tuple[Any, Any]:
    """The configured model (Groq key pool, then Gemini) with the rules adapter as the labelled fallback.
    CHABAGAN_REASONING=rules forces the deterministic adapter (hermetic tests, offline demos; labelled)."""
    rules = composition.reasoning_adapter("rules")
    if os.environ.get("CHABAGAN_REASONING", "llm") == "llm" and composition.llm_configured():
        try:
            return composition.reasoning_adapter(), rules
        except Exception:
            log.exception("LLM provider chain misconfigured; using the rules adapter (labelled)")
    return rules, None


def _corrections(store: Any) -> list[dict[str, Any]]:
    """Active human corrections (R14) are cited in the next prompt and shown as 'changed because of COR-n'."""
    try:
        rows = list(store.corrections()) if hasattr(store, "corrections") else []
    except Exception:  # noqa: BLE001
        return []
    out = []
    for r in rows:
        after, before = r.get("after") or {}, r.get("before") or {}
        text = (
            f"a human corrected {before.get('change_ref') or before.get('candidate_id') or '?'} -> "
            f"{after.get('change_ref') or after.get('target_label') or '?'} for {r['key'].get('mechanism')} "
            f"({r['key'].get('field_path')}): {r.get('rationale')}"
        )
        if r.get("active", True):  # one row per correction; matching is by its D17 key (domain), never by commit ID
            out.append(
                {
                    "id": r["id"],
                    "key": r["key"],
                    "text": text,
                    "actor": r.get("actor"),
                    "rationale": r.get("rationale"),
                    "after_ref": after.get("change_ref"),
                    "after_target": after.get("target_label"),
                    "before_ref": before.get("change_ref"),
                }
            )
    return out
