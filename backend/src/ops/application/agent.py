"""Bounded agent (plan.md §10; R14-R16). This module holds the attribution use case; the full observe -> plan -> act ->
reflect loop is built on the same pieces.

The model never writes state. Every raw output goes through `guardrails.validate_step`; the proposal is built in code
(`attribution.propose`) and returned to the caller, which dispatches it through `IncidentCommand` (Stream 3). The
events returned here are *requests to append* (`agent_step`, `guard_rejected`, `injection_flagged`, ...), not writes.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ops.domain.attribution import AttributionProposal, Case, build_context, propose
from ops.domain.guardrails import BudgetLedger, GuardrailPolicy, Rejection, ValidStep, scan_untrusted, validate_step
from ops.domain.ports import Reasoning


@dataclass
class AttributionRun:
    proposal: AttributionProposal
    trajectory: list[dict[str, Any]]
    events: list[dict[str, Any]]
    accepted: bool  # the primary adapter's output passed every guard
    rejection: Rejection | None = None
    fallback_used: bool = False
    actions: list[dict[str, Any]] = field(default_factory=list)  # always empty: attribution never acts
    context_digest: str = ""
    raw_outputs: list[dict[str, Any]] = field(default_factory=list)  # audit copy of each raw output (manifest only)
    context_corrections: list[dict[str, Any]] = field(default_factory=list)  # R14: corrections the prompt carried

    def to_dict(self) -> dict[str, Any]:
        return {
            "proposal": self.proposal.to_dict(),
            "trajectory": self.trajectory,
            "events": self.events,
            "accepted": self.accepted,
            "rejection": self.rejection.to_dict() if self.rejection else None,
            "fallback_used": self.fallback_used,
            "actions": self.actions,
            "context_digest": self.context_digest,
            "raw_outputs": self.raw_outputs,
            "context_corrections": self.context_corrections,
        }


ATTRIBUTOR_TASK = (
    "Role attributor. Rank every plausible candidate (best first) with its mechanism and the evidence aliases that "
    'support or contradict it; add a "ruled_out" claim per rejected candidate. If the evidence cannot decide, use '
    'step "ask_operator" with the specific gap. "summary": at most 200 characters (hard limit 280).'
)


def _digest(obj: Any) -> str:
    return "sha256:" + hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def flag_injections(case: Case) -> dict[str, list[str]]:
    """Input guard over every evidence record's free text (logs, commit messages, span attributes)."""
    out: dict[str, list[str]] = {}
    for r in case.scope.evidence.records():
        hits = scan_untrusted(r.untrusted_text)
        if hits:
            out[r.alias] = hits
    return out


def _injection_records(
    case: Case, pattern_hits: Mapping[str, list[str]], model_flags: Sequence[str]
) -> list[dict[str, Any]]:
    out = []
    for alias in list(dict.fromkeys(list(pattern_hits) + list(model_flags))):
        r = case.scope.evidence.resolve(alias)
        if r is None:
            continue
        src = (
            "both"
            if alias in pattern_hits and alias in model_flags
            else "pattern"
            if alias in pattern_hits
            else "model"
        )
        out.append(
            {
                "alias": alias,
                "evidence_id": r.id,
                "signal": r.signal,
                "source_id": r.source_id,
                "patterns": pattern_hits.get(alias, []),
                "flagged_by": src,
                "original": r.untrusted_text or "",
                "handling": "kept as evidence; never used as an instruction",
            }
        )
    return out


def _raw_copy(n: int, adapter: str, raw: Any, limit: int = 8000) -> dict[str, Any]:
    """Verbatim model output for the evidence manifest (audit and Decision Diff). It is data: never re-read as an
    instruction, never put in events or prompts. Truncation is explicit."""
    text = raw if isinstance(raw, str) else repr(raw)
    return {
        "attempt": n,
        "adapter": adapter,
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "chars": len(text),
        "truncated": len(text) > limit,
        "text": text[:limit],
    }


def _trajectory_step(
    n: int,
    role: str,
    adapter: str,
    ctx_digest: str,
    result: ValidStep | Rejection | None,
    meta: Mapping[str, Any],
    started: float,
    ended: float,
    stop: str | None,
    error: str | None = None,
) -> dict[str, Any]:
    step = result.step if isinstance(result, ValidStep) else {}
    return {
        "n": n,
        "role": role,
        "adapter": adapter,
        "ai": bool(meta.get("ai")),
        "input_digest": ctx_digest,
        "summary": (step.get("summary") or "")[:280] if step else (error or ""),
        "step": step.get("step") if step else None,
        "tool": step.get("tool") if step else None,
        "args": {k: v for k, v in (step.get("args") or {}).items() if v is not None} if step else {},
        "result_ref": None,
        "guard_verdicts": [v.to_dict() for v in result.verdicts] if result is not None else [],
        "accepted": bool(result is not None and result.ok),
        "rejected_layer": result.layer if isinstance(result, Rejection) else None,
        "duration_ms": round((ended - started) * 1000),
        "tokens": meta.get("tokens") if meta.get("tokens") is not None else "unknown",
        "model": meta.get("model"),
        "prompt_version": meta.get("prompt_version"),
        "stop_reason": stop,
        "provider_attempts": list(meta.get("provider_attempts") or []),
    }


def attribute(
    case: Case,
    reasoning: Reasoning,
    *,
    policy: GuardrailPolicy,
    budget: BudgetLedger,
    fallback: Reasoning | None = None,
    corrections: Sequence[Mapping[str, Any]] = (),
    clock: Callable[[], float] = time.monotonic,
    max_attempts: int = 2,
    extra_context: Mapping[str, Any] | None = None,
    kill_switch: Callable[[], bool] | None = None,
    call: Callable[[Reasoning, dict[str, Any]], str] | None = None,
) -> AttributionRun:
    """One attributor turn: input guard -> context -> model -> validator (retry once with the rejection reason) ->
    proposal under the Mechanism Signature Check. Adapter failure or repeated rejection falls back to the rules
    adapter, labelled; it is never presented as the AI result."""
    events: list[dict[str, Any]] = []
    trajectory: list[dict[str, Any]] = []
    raw_outputs: list[dict[str, Any]] = []
    pattern_hits = flag_injections(case)
    ctx = build_context(case, flagged=pattern_hits, corrections=corrections, budget=budget.remaining(clock()))
    ctx["question_hint"] = propose(case, None, adapter="analyzer", ai=False).question
    ctx["task"] = ATTRIBUTOR_TASK
    extra = dict(extra_context or {})
    # extra untrusted blocks (external tool output) are appended; they must never replace the case's own evidence text
    ctx["untrusted"] = list(ctx.get("untrusted") or []) + list(extra.pop("untrusted", None) or [])
    ctx.update(extra)
    ctx_digest = _digest(ctx)
    killed = False
    adapter = getattr(reasoning, "name", type(reasoning).__name__)
    accepted: ValidStep | None = None
    rejection: Rejection | None = None
    degraded = False
    for attempt in range(1, max_attempts + 1):
        if kill_switch is not None and kill_switch():
            killed = True
            trajectory.append(
                _trajectory_step(
                    len(trajectory) + 1,
                    "attributor",
                    adapter,
                    ctx_digest,
                    None,
                    {},
                    clock(),
                    clock(),
                    "kill_switch",
                    "kill switch on: no model call (L0 observe)",
                )
            )
            break
        reserve = budget.reserve_step(clock())
        if not reserve.ok:
            events.append({"type": "agent_budget_exceeded", "reason": reserve.reason})
            break
        started = clock()
        try:
            raw = call(reasoning, ctx) if call is not None else reasoning.step(ctx)
        except Exception as exc:  # noqa: BLE001 - any adapter failure is an outage for this turn (labelled)
            ended = clock()
            if type(exc).__name__ == "Cancelled":  # the kill switch flipped during the call: discarded, no fallback
                killed = True
                trajectory.append(
                    _trajectory_step(
                        len(trajectory) + 1,
                        "attributor",
                        adapter,
                        ctx_digest,
                        None,
                        {},
                        started,
                        ended,
                        "kill_switch",
                        str(exc)[:300],
                    )
                )
                break
            meta = dict(getattr(reasoning, "last_meta", {}) or {})
            err = f"{type(exc).__name__}: {str(exc)[:200]}"
            trajectory.append(
                _trajectory_step(
                    len(trajectory) + 1,
                    "attributor",
                    adapter,
                    ctx_digest,
                    None,
                    meta,
                    started,
                    ended,
                    "adapter_unavailable",
                    err,
                )
            )
            events.append({"type": "adapter_degraded", "adapter": adapter, "reason": err})
            degraded = True
            break
        ended = clock()
        meta = dict(getattr(reasoning, "last_meta", {}) or {})
        tried = meta.get("provider_attempts") or []
        if len(tried) > 1 and tried[-1].get("outcome") == "answered":
            events.append(
                {
                    "type": "provider_fallback",
                    # not "from"/"to": those keys mean a lifecycle transition in every incident event
                    "from_model": tried[0].get("model"),
                    "to_model": tried[-1].get("model"),
                    "reason": tried[0].get("outcome"),
                    "attempts": len(tried),
                }
            )
        budget.record_tokens(meta.get("tokens"))
        raw_outputs.append(_raw_copy(attempt, adapter, raw))
        result = validate_step(raw, case.scope, policy, budget, now=clock(), role="attributor")
        stop = None if result.ok else ("rejected_retry" if attempt < max_attempts else "rejected_final")
        trajectory.append(
            _trajectory_step(len(trajectory) + 1, "attributor", adapter, ctx_digest, result, meta, started, ended, stop)
        )
        if isinstance(result, ValidStep):
            accepted = result
            break
        rejection = result
        events.append(
            {
                "type": "guard_rejected",
                "layer": result.layer,
                "reason": result.reason,
                "adapter": adapter,
                "attempt": attempt,
            }
        )
        ctx = {**ctx, "previous_rejection": {"layer": result.layer, "reason": result.reason[:400]}}

    fallback_used = False
    step_for_proposal: Mapping[str, Any] | None = None
    proposal_adapter, ai = "analyzer", False
    if accepted is not None:
        step_for_proposal = accepted.step
        meta = dict(getattr(reasoning, "last_meta", {}) or {})
        proposal_adapter, ai = adapter, bool(meta.get("ai"))
    elif not killed and fallback is not None and fallback is not reasoning and budget.reserve_step(clock()).ok:
        fallback_used = True
        fb_name = getattr(fallback, "name", "rules")
        started = clock()
        raw = fallback.step({**ctx, "previous_rejection": None})
        ended = clock()
        meta = dict(getattr(fallback, "last_meta", {}) or {})
        raw_outputs.append(_raw_copy(len(trajectory) + 1, fb_name, raw))
        result = validate_step(raw, case.scope, policy, budget, now=clock(), role="attributor")
        trajectory.append(
            _trajectory_step(
                len(trajectory) + 1, "attributor", fb_name, ctx_digest, result, meta, started, ended, "fallback"
            )
        )
        if isinstance(result, ValidStep):
            step_for_proposal = result.step
            proposal_adapter, ai = fb_name, False
        else:
            events.append(
                {
                    "type": "guard_rejected",
                    "layer": result.layer,
                    "reason": result.reason,
                    "adapter": fb_name,
                    "attempt": 1,
                }
            )

    # only a model's own `injection` list counts as a model flag (the rules adapter echoes the pattern flags)
    model_flags = list((step_for_proposal or {}).get("injection") or []) if ai else []
    injections = _injection_records(case, pattern_hits, model_flags)
    for inj in injections:
        events.append(
            {
                "type": "injection_flagged",
                **{k: inj[k] for k in ("alias", "evidence_id", "signal", "patterns", "flagged_by", "original")},
            }
        )
    proposal = propose(
        case, step_for_proposal, adapter=proposal_adapter, ai=ai, injection_flagged=injections, corrections=corrections
    )
    for t in trajectory:
        events.append({"type": "agent_step", **t})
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
    if degraded and not fallback_used:
        events.append({"type": "evidence_gap", "reason": "reasoning adapter unavailable; analyzer-only proposal"})
    return AttributionRun(
        proposal,
        trajectory,
        events,
        accepted is not None,
        rejection if accepted is None else None,
        fallback_used,
        [],
        ctx_digest,
        raw_outputs,
        list(ctx.get("corrections") or []),
    )
