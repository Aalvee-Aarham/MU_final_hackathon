"""Steps 9-12 of the investigation with a real model (application layer): predictions, a permuted attribution vote,
code validation and a slot-filled explanation. Used by `investigate` when the reasoning adapter serves the
`predictor`/`proposer`/`explainer` roles (the Laya + small-model profiles).

Every model call goes through the same discipline as the rest of the agent: kill switch read first, a budget step
reserved, the call made cancellable, the raw output kept for audit, the output parsed against a closed shape whose
enums are exactly what the model was shown (`domain.deliberation`). The decision is code's: a disagreement between
runs, an unsupported citation or too few valid answers becomes request_review; a proposal still passes every gate in
`attribution.propose`. The model never writes state and this module never acts (`actions` is always empty).
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ops.application.agent import AttributionRun, _injection_records, _raw_copy, _trajectory_step, attribute
from ops.domain import deliberation as dl
from ops.domain.attribution import Case, matching_corrections, propose
from ops.domain.guardrails import BudgetLedger, GuardrailPolicy, Rejection, ValidStep, Verdict
from ops.domain.ports import Reasoning

PREDICTOR_TASK = (
    "Role predictor. For EACH candidate, predict what must be true IF that change caused this incident: mechanism "
    "(the failure mode its changed field would produce), failing_service (the service that would fail) and timing "
    "(before_onset or after_onset, from its effective_at and the onset). Judge each candidate on its own change; do "
    "not decide which candidate is the cause."
)
PROPOSER_TASK = (
    "Role proposer. candidate_id: the candidate whose confirmed predictions and evidence explain the observed failure, "
    'or "none". decision: "propose" when that candidate has a confirmed prediction and no contradicted one; '
    '"request_review" when two or more candidates fit equally well; "abstain" when no candidate fits (candidate_id '
    '"none"). prediction_ids: confirmed predictions of that candidate. evidence_ids: evidence that supports it. '
    "summary: the reason, under 20 words."
)
EXPLAINER_TASK = (
    "Role explainer. Write at most 4 short English sentences for an on-call engineer about the decision. Write a "
    "{slot} name from `slots` instead of any value (for example {target}, {field_change}, {onset}); never write "
    'digits. Every sentence cites one or more ids from `ids` in "cites", for example '
    '{"text": "{target} changed {field_change} before {onset}.", "cites": ["P1"]}.'
)


def _digest(obj: Any) -> str:
    return "sha256:" + hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


class _Calls:
    """Guarded model calls for the three roles; collects trajectory, events and raw outputs in order."""

    def __init__(
        self,
        case: Case,
        reasoning: Reasoning,
        *,
        budget: BudgetLedger,
        kill: Callable[[], bool],
        clock: Callable[[], float],
        call: Callable[[Reasoning, dict[str, Any]], str],
        first_n: int,
    ) -> None:
        self.case, self.reasoning, self.budget, self.kill, self.clock, self.call = (
            case,
            reasoning,
            budget,
            kill,
            clock,
            call,
        )
        self.adapter = getattr(reasoning, "name", type(reasoning).__name__)
        self.trajectory: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.raw_outputs: list[dict[str, Any]] = []
        self.n = first_n
        self.stopped: str | None = None
        self.model_answered = False

    def run(self, role: str, ctx: dict[str, Any], schema: Mapping[str, Any]) -> dict[str, Any] | None:
        if self.stopped:
            return None
        self.n += 1
        digest = _digest(ctx)
        now = self.clock()
        if self.kill():
            self.stopped = "kill_switch"
            self.trajectory.append(
                _trajectory_step(
                    self.n, role, self.adapter, digest, None, {}, now, now, "kill_switch", "kill switch on"
                )
            )
            return None
        reserve = self.budget.reserve_step(now)
        if not reserve.ok:
            self.stopped = "budget"
            self.events.append({"type": "agent_budget_exceeded", "reason": reserve.reason, "phase": role})
            self.trajectory.append(
                _trajectory_step(self.n, role, self.adapter, digest, None, {}, now, now, "budget", reserve.reason)
            )
            return None
        started = self.clock()
        try:
            raw = self.call(self.reasoning, {**ctx, "response_schema": dict(schema)})
        except Exception as exc:  # noqa: BLE001 - adapter failure or a cancelled call ends the model phase (labelled)
            meta = dict(getattr(self.reasoning, "last_meta", {}) or {})
            killed = type(exc).__name__ == "Cancelled"
            self.stopped = "kill_switch" if killed else "adapter_unavailable"
            err = f"{type(exc).__name__}: {str(exc)[:200]}"
            self.trajectory.append(
                _trajectory_step(
                    self.n, role, self.adapter, digest, None, meta, started, self.clock(), self.stopped, err
                )
            )
            if not killed:
                self.events.append({"type": "adapter_degraded", "adapter": self.adapter, "reason": err, "role": role})
            return None
        meta = dict(getattr(self.reasoning, "last_meta", {}) or {})
        self.budget.record_tokens(meta.get("tokens"))
        self.raw_outputs.append(_raw_copy(self.n, self.adapter, raw))
        parsed = dl.parse(raw, schema)
        result: ValidStep | Rejection
        if parsed.ok:
            result = ValidStep({"step": role, **(parsed.value or {})}, (Verdict("output", True, "pass"),))
        else:
            layer = parsed.layer or "output"
            result = Rejection(layer, parsed.reason, (Verdict(layer, False, parsed.reason),), str(raw))
            self.events.append(
                {
                    "type": "guard_rejected",
                    "layer": layer,
                    "reason": parsed.reason,
                    "adapter": self.adapter,
                    "role": role,
                }
            )
        t = _trajectory_step(
            self.n, role, self.adapter, digest, result, meta, started, self.clock(), None if parsed.ok else "rejected"
        )
        t["step"] = role
        self.trajectory.append(t)
        if parsed.ok:
            self.model_answered = self.model_answered or bool(meta.get("ai"))
        return parsed.value if parsed.ok else None


def deliberate(
    case: Case,
    reasoning: Reasoning,
    *,
    policy: GuardrailPolicy,
    budget: BudgetLedger,
    fallback: Reasoning | None = None,
    corrections: Sequence[Mapping[str, Any]] = (),
    clock: Callable[[], float] = time.monotonic,
    kill_switch: Callable[[], bool] | None = None,
    call: Callable[[Reasoning, dict[str, Any]], str] | None = None,
    tool_results: Sequence[Mapping[str, Any]] = (),
    first_n: int = 0,
    votes: int = 3,
    flagged: Mapping[str, list[str]] | None = None,
) -> AttributionRun:
    kill = kill_switch or (lambda: False)
    calls = _Calls(
        case,
        reasoning,
        budget=budget,
        kill=kill,
        clock=clock,
        call=call or (lambda r, c: r.step(c)),
        first_n=first_n,
    )
    rows = dl.candidate_rows(case)
    cand_ids = [r["id"] for r in rows]
    evidence = dl.visible_evidence(case)
    ev_ids = [e["alias"] for e in evidence]
    matched = [
        {"id": c.get("id"), "text": c.get("text"), "key": c.get("key")}
        for c, _ in matching_corrections(case, corrections)
    ]
    read = [
        {"tool": t.get("tool"), "records": [r.get("alias") for r in (t.get("records") or [])][:12]}
        for t in tool_results
    ]
    base = {
        "incident": {
            "onset": case.onset.isoformat() if case.onset else None,
            "protocol": case.observations.protocol,
            "mesh_mode": case.observations.mesh_mode,
        },
        "observed": dl.observed(case) or "no failure signal in the analysis window",
    }

    # step 9: predictions (one retry after a rejection), checked by code
    p_schema = dl.predictor_schema(case)
    pctx = {
        "role": "predictor",
        "task": PREDICTOR_TASK,
        **base,
        "candidates": rows,
        "max_tokens": 60 * max(1, min(len(rows), 8)) + 40,
    }
    doc = calls.run("predictor", pctx, p_schema) if rows else None
    if doc is None and rows and not calls.stopped:
        doc = calls.run("predictor", {**pctx, "previous_rejection": calls.events[-1:] or None}, p_schema)
    predictions = dl.check_predictions(case, doc or {})
    pred_view = [p.to_dict() for p in predictions]
    pred_ids = [p.id for p in predictions]

    # step 10: the same question with the candidates in different orders
    order = {r["id"]: r for r in rows}
    s_schema = dl.proposer_schema(cand_ids, ev_ids, pred_ids)
    ballot: list[dict[str, Any] | None] = []
    for perm in dl.permutations(cand_ids, votes) if rows else []:
        vctx = {
            "role": "proposer",
            "task": PROPOSER_TASK,
            **base,
            "candidates": [order[i] for i in perm],
            "predictions": pred_view,
            "evidence": evidence,
            "read_by_triage": read,
            "gaps": (case.evidence_gaps + case.join_gaps)[:6],
            **({"corrections": [{"id": m["id"], "text": m["text"]} for m in matched]} if matched else {}),
            "max_tokens": 160,
        }
        ballot.append(calls.run("proposer", vctx, s_schema))
        if calls.stopped:
            break

    # degraded: candidates exist but no model answered (outage, kill switch, budget) -> labelled rules fallback, as in
    # `attribute`. With no candidate at all there is nothing to vote on: code abstains below (not a model decision).
    if rows and not calls.model_answered:
        killed = calls.stopped == "kill_switch"
        run = attribute(
            case,
            fallback if (fallback is not None and not killed) else reasoning,
            policy=policy,
            budget=budget,
            fallback=None,
            corrections=corrections,
            clock=clock,
            kill_switch=(lambda: True) if killed or fallback is None else None,
        )
        for t in run.trajectory:
            t["n"] += calls.n
        run.trajectory = calls.trajectory + run.trajectory
        run.events = calls.events + [{"type": "agent_step", **t} for t in calls.trajectory] + run.events
        run.raw_outputs = calls.raw_outputs + run.raw_outputs
        run.fallback_used = fallback is not None and not killed
        run.deliberation = {"predictions": pred_view, "decision": None, "degraded": calls.stopped or "no valid answer"}
        return run

    # steps 10-11: combine and validate (code)
    decision = (
        dl.combine_votes(ballot, predictions, cand_ids, ev_ids, min_valid=min(2, len(ballot)))
        if rows
        else dl.Decision("abstain", None, [], [], "no change candidate in the searched sources")
    )
    step = dl.to_attribution_step(case, decision, predictions)
    injections = _injection_records(case, flagged or {}, [])
    voted = any(v is not None for v in ballot)
    proposal = propose(
        case,
        step,
        adapter=calls.adapter if voted else "analyzer",
        ai=voted,
        injection_flagged=injections,
        corrections=corrections,
    )
    if decision.decision != "propose":
        proposal.model_question = f"{decision.decision}: {decision.reason}"[:400]

    # step 12: explanation (slots filled by code), with code-listed unknowns
    slots = dl.slot_values(case, decision.candidate_id)
    known = [*pred_ids, *ev_ids, *cand_ids]
    ectx = {
        "role": "explainer",
        "task": EXPLAINER_TASK,
        "decision": {
            "decision": decision.decision,
            "candidate_id": decision.candidate_id,
            "reason": decision.reason,
            "code_declined": proposal.declined,
        },
        "slots": slots,
        "predictions": [p for p in pred_view if p["id"] in decision.prediction_ids] or pred_view[:4],
        "ids": known,
        "max_tokens": 360,
    }
    edoc = calls.run("explainer", ectx, dl.explainer_schema(known)) if not calls.stopped else None
    sentences, dropped = dl.compile_explanation(edoc, slots, known)
    source = "model (slots filled by code)" if sentences else "template (code; no valid model sentence)"
    if not sentences:
        sentences = dl.template_explanation(case, decision)

    events = list(calls.events)
    events += [{"type": "agent_step", **t} for t in calls.trajectory]
    for inj in injections:
        events.append(
            {
                "type": "injection_flagged",
                **{k: inj[k] for k in ("alias", "evidence_id", "signal", "patterns", "flagged_by", "original")},
            }
        )
    for a in proposal.corrections_applied:
        events.append(
            {
                "type": "correction_reused",
                "correction_id": a["id"],
                "effect": a["effect"],
                "candidate": a["candidate"],
                "change_ref": a["change_ref"],
                "actor": a.get("actor"),
            }
        )
    if proposal.declined:
        events.append(
            {
                "type": "cause_declined",
                "question": proposal.question,
                "missing": proposal.missing,
                "adapter": proposal.adapter,
                "ai": proposal.ai,
            }
        )
    else:
        top = proposal.candidates[0]
        events.append(
            {
                "type": "cause_attributed",
                "candidate": top["id"],
                "target": top["target"],
                "change_ref": top["change_ref"],
                "mechanism": top["mechanism"],
                "fields": top["fields"],
                "supporting": top["supporting"],
                "adapter": proposal.adapter,
                "ai": proposal.ai,
                "status": "proposed",
            }
        )
    run = AttributionRun(
        proposal=proposal,
        trajectory=calls.trajectory,
        events=events,
        accepted=voted,  # the model's own answers passed the output guard and formed the (code-validated) decision
        rejection=None,
        fallback_used=False,
        actions=[],
        context_digest=_digest({"rows": rows, "evidence": evidence, "predictions": pred_view}),
        raw_outputs=calls.raw_outputs,
        context_corrections=matched,
    )
    run.deliberation = {
        "predictions": pred_view,
        "decision": decision.to_dict(),
        "explanation": {"sentences": sentences, "source": source, "dropped": dropped},
        "unknowns": dl.unknowns(case, predictions),
        "label": "steps 9-12: model predictions/votes/prose; every verdict and gate is code",
    }
    return run
