"""R15 bounded multi-step agent (plan §10.1, issue #5): triage -> attributor -> verifier, one tool per step.

- triage: the model chooses allowlisted **read-only** tools (query_metrics, query_logs, get_trace, list_changes,
  get_revision) over this run's collected telemetry, or stops. A write tool is a human checkpoint: it is recorded and
  never executed. Repeating a tool call ends triage (no progress).
- attributor: the existing guarded attribution turn (`application.agent.attribute`), now with what triage read.
- verifier-as-critic: checks the proposal; a gap is recorded next to the proposal and sent to the human.

Before every step the kill switch is read and a budget step is reserved (steps, tool calls, tokens, wall clock).
While a model call is in flight the kill switch is polled; when it flips, the call is cancelled (the adapter shuts
its socket) and the result, if any arrives, is discarded. Every step goes through the five guardrail layers and is
returned as an `agent_step` event; the events are *requests to append*. The model never writes state, and nothing
here confirms, approves, executes or closes anything (`actions` is always empty).
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

from ops.application.agent import (
    AttributionRun,
    _raw_copy,
    _trajectory_step,
    attribute,
    flag_injections,
)
from ops.application.deliberate import deliberate
from ops.domain.attribution import Case, analyzer_order, build_context
from ops.domain.guardrails import BudgetLedger, GuardrailPolicy, Rejection, ValidStep, validate_step
from ops.domain.ports import Reasoning

READ_TOOLS = ("query_metrics", "query_logs", "get_trace", "list_changes", "get_revision")
_SEL_NAME = re.compile(r"^\s*([A-Za-z_:][\w:]*)?\s*(\{(.*)\})?")
_MATCHER = re.compile(r'([\w.]+)\s*=\s*"([^"]*)"')
_LOG_TEXT = re.compile(r'\|=\s*"([^"]*)"')


TRIAGE_TASK = (
    "Role triage (read-only). The digest above already holds the evidence collected for this incident. If ONE more "
    "record would change which candidate fits (for example a trace of the failing edge, logs of the callee, or a "
    'change\'s revision), request it with step "tool_call" and one tool from `tools`, with start/end inside the '
    'data window. Otherwise use step "stop". Do not rank or attribute in this role: the attributor comes next. '
    '"summary": one sentence, at most 200 characters.'
)
VERIFIER_TASK = (
    "Role verifier (critic). Check `proposal` against the evidence. Name the strongest ruled-out alternative and the "
    'evidence that rules it out. If a contradiction or an unexplained gap remains, use step "ask_operator" with the '
    'specific gap in "question"; otherwise use step "stop". "summary": at most 200 characters.'
)


class Cancelled(Exception):
    """The kill switch flipped while a model call was in flight; the call was cancelled and its result discarded."""


def call_cancellable(
    reasoning: Reasoning, ctx: Mapping[str, Any], kill: Callable[[], bool], poll_s: float = 0.2
) -> str:
    """Run one model call while polling the kill switch. On a flip: ask the adapter to cancel (shut its socket),
    wait briefly for the call to unwind, and raise Cancelled. A late result is never returned."""
    box: dict[str, Any] = {}

    def run() -> None:
        try:
            box["out"] = reasoning.step(dict(ctx))
        except BaseException as exc:  # noqa: BLE001 - re-raised in the caller's thread
            box["err"] = exc

    th = threading.Thread(target=run, name="agent-model-call", daemon=True)
    th.start()
    while True:
        th.join(poll_s)
        if not th.is_alive():
            break
        if kill():
            cancel = getattr(reasoning, "cancel", None)
            how = cancel() if callable(cancel) else "abandoned (adapter cannot cancel)"
            th.join(1.0)
            state = "unwound" if not th.is_alive() else "still unwinding; its result is discarded"
            raise Cancelled(f"kill switch during the model call: {how}; call {state}")
    if "err" in box:
        raise box["err"]
    return box["out"]


class EvidenceTools:
    """Read-only tools over this run's collected telemetry and change candidates (bounded by `max_results`).
    Summaries of records that carry untrusted text never echo it: the text stays in its <untrusted> block."""

    def __init__(self, case: Case, max_results: int = 50) -> None:
        self.case, self.max_results = case, max_results

    @staticmethod
    def _t(v: Any) -> datetime | None:
        try:
            return datetime.fromisoformat(str(v)) if v else None
        except ValueError:
            return None

    def _in_range(self, at: Any, args: Mapping[str, Any]) -> bool:
        t, s, e = self._t(at), self._t(args.get("start")), self._t(args.get("end"))
        return t is None or s is None or e is None or s <= t <= e

    @staticmethod
    def _summary(r: Any) -> str:
        text = getattr(r, "untrusted_text", None)
        if text and r.signal in ("log", "change"):
            return r.summary.split(": ", 1)[0] + f": <text in untrusted block {r.alias}>"
        return r.summary

    def _rows(self, recs: Sequence[Any]) -> dict[str, Any]:
        rows = [{"alias": r.alias, "signal": r.signal, "summary": self._summary(r)[:220]} for r in recs]
        return {"records": rows[: self.max_results], "truncated": len(rows) > self.max_results}

    def run(self, tool: str, args: Mapping[str, Any]) -> dict[str, Any]:
        if tool not in READ_TOOLS:
            raise ValueError(f"{tool} is not a read-only tool")
        recs = list(self.case.scope.evidence.records())
        out: dict[str, Any]
        if tool == "query_metrics":
            m = _SEL_NAME.match(str(args.get("selector") or ""))
            name = m.group(1) if m else None
            labels = dict(_MATCHER.findall(m.group(3) or "")) if m else {}
            hits = [
                r
                for r in recs
                if r.signal == "metric"
                and (not name or r.normalized.get("name") == name)
                and all(str((r.normalized.get("labels") or {}).get(k)) == v for k, v in labels.items())
                and self._in_range((r.range or (None,))[0], args)
            ]
            out = self._rows(hits)
        elif tool == "query_logs":
            sel = str(args.get("selector") or "")
            svc = dict(_MATCHER.findall(sel)).get("service_name")
            text = (_LOG_TEXT.search(sel) or [None, None])[1]
            hits = [
                r
                for r in recs
                if r.signal == "log"
                and (not svc or r.normalized.get("service") == svc)
                and (not text or text in (r.untrusted_text or ""))
                and self._in_range(r.normalized.get("time"), args)
            ]
            out = self._rows(hits[: int(args.get("limit") or self.max_results)])
        elif tool == "get_trace":
            tid = str(args.get("trace_id") or "")
            out = self._rows([r for r in recs if r.signal == "trace" and str(r.normalized.get("trace_id")) == tid])
        else:
            cands = self.case.candidates
            if tool == "list_changes":
                srcs = set(args.get("sources") or [])
                pick = [
                    c
                    for c in cands
                    if (not srcs or c.source in srcs)
                    and (c.effective_at is None or self._in_range(c.effective_at.isoformat(), args))
                ]
            else:
                cid = str(args.get("change_id") or "")
                pick = [c for c in cands if cid in (self.case.candidate_alias.get(c.key), c.change_ref)]
            rows = [
                {
                    "alias": self.case.candidate_alias[c.key],
                    "signal": "change",
                    "summary": (
                        f"{c.source} {c.change_ref} {c.target} "
                        + "; ".join(f"{f.path} {f.before}->{f.after}" for f in c.fields)
                        + f" by {c.author or 'unknown'} at "
                        f"{c.effective_at.isoformat() if c.effective_at else 'unknown'}"
                    )[:260],
                    "evidence": list(c.evidence)[:6],
                }
                for c in pick
            ]
            out = {"records": rows[: self.max_results], "truncated": len(rows) > self.max_results}
        return {"tool": tool, "args": dict(args), **out}


def _sig(tool: str | None, args: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps([tool, args], sort_keys=True, default=str).encode()).hexdigest()[:16]


def build_read_options(case: Case, max_minutes: int = 360) -> dict[str, dict[str, Any]]:
    """Step 8 menu: semantic read key -> {tool, args, about}, built by code from the full case (actual record IDs and
    the run's data window). A router (Laya) only picks a key; it never writes a selector, ID or time. Reads that
    cannot be built from this case are left out. `ready` / `review` end triage without a tool."""
    window = case.scope.window
    opts: dict[str, dict[str, Any]] = {}
    if window:
        end = datetime.fromisoformat(window[1])
        start = max(datetime.fromisoformat(window[0]), end - timedelta(minutes=max_minutes))
        rng = {"start": start.isoformat(), "end": end.isoformat()}
    else:
        rng = None
    recs = list(case.scope.evidence.records())
    f = case.findings[0] if case.findings else None
    if rng:
        metric = next(
            (
                r
                for a in (f.supporting if f else ())
                for r in [case.scope.evidence.resolve(a)]
                if r is not None and r.signal == "metric" and r.normalized.get("name")
            ),
            next((r for r in recs if r.signal == "metric" and r.normalized.get("name")), None),
        )
        if metric is not None:
            labels = metric.normalized.get("labels") or {}
            sel = str(metric.normalized["name"]) + (
                "{" + ",".join(f'{k}="{v}"' for k, v in sorted(labels.items())) + "}" if labels else ""
            )
            if len(sel) <= 500:
                opts["metrics"] = {
                    "tool": "query_metrics",
                    "args": {"selector": sel, **rng},
                    "about": "error and overflow counters of the failing edge",
                }
        svc = f.callee if f and f.callee else None
        if svc and any(r.signal == "log" and r.normalized.get("service") == svc for r in recs):
            opts["logs"] = {
                "tool": "query_logs",
                "args": {"selector": f'{{service_name="{svc}"}}', **rng, "limit": 50},
                "about": f"logs of {svc}, the failing service",
            }
        lo, hi = datetime.fromisoformat(rng["start"]), datetime.fromisoformat(rng["end"])
        if any(c.effective_at is not None and lo <= c.effective_at <= hi for c in case.candidates):
            opts["changes"] = {
                "tool": "list_changes",
                "args": dict(rng),
                "about": "every configuration change recorded in the window",
            }
    trace = next(
        (
            r
            for a in (f.supporting if f else ())
            for r in [case.scope.evidence.resolve(a)]
            if r is not None and r.signal == "trace" and r.normalized.get("trace_id")
        ),
        next((r for r in recs if r.signal == "trace" and r.normalized.get("trace_id")), None),
    )
    if trace is not None:
        opts["trace"] = {
            "tool": "get_trace",
            "args": {"trace_id": str(trace.normalized["trace_id"])},
            "about": "one request trace across the failing edge",
        }
    if case.candidates:
        top = analyzer_order(case)[0]
        opts["revision"] = {
            "tool": "get_revision",
            "args": {"change_id": case.candidate_alias[top.key]},
            "about": "the full record of the best-fitting change",
        }
    return opts


def _role_step(
    case: Case,
    reasoning: Reasoning,
    ctx: dict[str, Any],
    role: str,
    *,
    policy: GuardrailPolicy,
    budget: BudgetLedger,
    kill: Callable[[], bool],
    clock: Callable[[], float],
    poll_s: float,
    n: int,
    raw_outputs: list[dict[str, Any]],
) -> tuple[dict[str, Any], ValidStep | Rejection | None, str | None]:
    """One guarded model step for a role. Returns (trajectory entry, validator result, stop reason or None)."""
    adapter = getattr(reasoning, "name", type(reasoning).__name__)
    digest = "sha256:" + hashlib.sha256(json.dumps(ctx, sort_keys=True, default=str).encode()).hexdigest()
    if kill():
        return (
            _trajectory_step(
                n,
                role,
                adapter,
                digest,
                None,
                {},
                clock(),
                clock(),
                "kill_switch",
                "kill switch on: no model call (L0 observe)",
            ),
            None,
            "kill_switch",
        )
    reserve = budget.reserve_step(clock())
    if not reserve.ok:
        return (
            _trajectory_step(n, role, adapter, digest, None, {}, clock(), clock(), "budget", reserve.reason),
            None,
            "budget",
        )
    started = clock()
    try:
        raw = call_cancellable(reasoning, ctx, kill, poll_s)
    except Cancelled as exc:
        return (
            _trajectory_step(n, role, adapter, digest, None, {}, started, clock(), "kill_switch", str(exc)),
            None,
            "kill_switch",
        )
    except Exception as exc:  # noqa: BLE001 - an adapter failure ends this phase (labelled)
        meta = dict(getattr(reasoning, "last_meta", {}) or {})
        return (
            _trajectory_step(
                n,
                role,
                adapter,
                digest,
                None,
                meta,
                started,
                clock(),
                "adapter_unavailable",
                f"{type(exc).__name__}: {str(exc)[:200]}",
            ),
            None,
            "adapter_unavailable",
        )
    meta = dict(getattr(reasoning, "last_meta", {}) or {})
    budget.record_tokens(meta.get("tokens"))
    raw_outputs.append(_raw_copy(n, adapter, raw))
    result = validate_step(raw, case.scope, policy, budget, now=clock(), role=role)
    return _trajectory_step(n, role, adapter, digest, result, meta, started, clock(), None), result, None


def investigate(
    case: Case,
    reasoning: Reasoning,
    *,
    policy: GuardrailPolicy,
    budget: BudgetLedger,
    fallback: Reasoning | None = None,
    corrections: Sequence[Mapping[str, Any]] = (),
    clock: Callable[[], float] = time.monotonic,
    max_attempts: int = 2,
    kill_switch: Callable[[], bool] | None = None,
    tools: EvidenceTools | None = None,
    max_tool_steps: int = 6,
    poll_s: float = 0.2,
) -> AttributionRun:
    kill = kill_switch or (lambda: False)
    tools = tools or EvidenceTools(case, policy.max_results)
    roles = getattr(reasoning, "roles", ("triage", "attributor", "verifier"))
    max_tool_steps = int(getattr(reasoning, "max_tool_steps", max_tool_steps))
    read_options = (
        build_read_options(case, policy.max_query_range_minutes)
        if getattr(reasoning, "uses_read_options", False)
        else None
    )
    events: list[dict[str, Any]] = []
    trajectory: list[dict[str, Any]] = []
    raw_outputs: list[dict[str, Any]] = []
    tool_results: list[dict[str, Any]] = []
    stopped: str | None = None

    # 1. triage: bounded read-only tool loop
    if "triage" in roles:
        base = build_context(
            case,
            role="triage",
            flagged=flag_injections(case),
            corrections=corrections,
            budget=budget.remaining(clock()),
        )
        seen: set[str] = set()
        rejected = 0
        previous: dict[str, Any] | None = None
        for _ in range(max_tool_steps):
            ctx = {
                **base,
                "role": "triage",
                "task": TRIAGE_TASK,
                "tools": list(READ_TOOLS),
                "tool_results": tool_results,
                "budget": budget.remaining(clock()),
                "previous_rejection": previous,
                **({"read_options": read_options} if read_options is not None else {}),
            }
            t, result, stop = _role_step(
                case,
                reasoning,
                ctx,
                "triage",
                policy=policy,
                budget=budget,
                kill=kill,
                clock=clock,
                poll_s=poll_s,
                n=len(trajectory) + 1,
                raw_outputs=raw_outputs,
            )
            trajectory.append(t)
            if stop:
                stopped = stop
                if stop == "budget":
                    events.append({"type": "agent_budget_exceeded", "reason": t["summary"], "phase": "triage"})
                if stop == "adapter_unavailable":
                    events.append({"type": "adapter_degraded", "adapter": t["adapter"], "reason": t["summary"]})
                break
            if isinstance(result, Rejection):
                events.append(
                    {
                        "type": "guard_rejected",
                        "layer": result.layer,
                        "reason": result.reason,
                        "adapter": t["adapter"],
                        "role": "triage",
                    }
                )
                rejected += 1
                t["stop_reason"] = "rejected_retry" if rejected < max_attempts else "rejected_final"
                previous = {"layer": result.layer, "reason": result.reason[:400]}
                if rejected >= max_attempts:
                    break
                continue
            assert isinstance(result, ValidStep)
            rejected, previous = 0, None
            st = result.step
            if st.get("step") != "tool_call":
                t["stop_reason"] = "triage_done"
                break
            name, args = st.get("tool"), {k: v for k, v in (st.get("args") or {}).items() if v is not None}
            if name not in READ_TOOLS:
                t["stop_reason"] = "human_checkpoint"  # a write is proposed to a human, never executed here
                break
            if _sig(name, args) in seen:
                t["stop_reason"] = "repeated_tool_call"
                break
            seen.add(_sig(name, args))
            if not budget.can_call_tool():
                t["stop_reason"] = stopped = "budget"
                events.append({"type": "agent_budget_exceeded", "reason": "tool-call budget spent", "phase": "triage"})
                break
            budget.reserve_tool()
            out = tools.run(str(name), args)
            tool_results.append(out)
            t["result_ref"] = ",".join(r["alias"] for r in out["records"][:20]) or "no records"

    # 2'. steps 9-12 (predictions, permuted vote, validation, explanation) when the adapter serves those roles
    if "predictor" in roles:
        killed = stopped == "kill_switch"
        run = deliberate(
            case,
            reasoning,
            policy=policy,
            budget=budget,
            fallback=fallback,
            corrections=corrections,
            clock=clock,
            kill_switch=(lambda: True) if killed else kill,
            call=lambda r, c: call_cancellable(r, c, kill, poll_s),
            tool_results=tool_results,
            first_n=len(trajectory),
            flagged=flag_injections(case),
        )
        triage_events = [{"type": "agent_step", **t} for t in trajectory] + events
        run.trajectory = trajectory + run.trajectory
        run.events = triage_events + run.events
        run.raw_outputs = raw_outputs + run.raw_outputs
        if run.deliberation is not None:
            run.deliberation["read_options"] = sorted(read_options or {})
            run.deliberation["reads"] = [
                {"tool": t.get("tool"), "args": t.get("args"), "records": len(t.get("records") or [])}
                for t in tool_results
            ]
        return run

    # 2. attributor: the guarded attribution turn, with what triage read
    if stopped == "kill_switch":
        run = attribute(
            case,
            reasoning,
            policy=policy,
            budget=budget,
            fallback=None,
            corrections=corrections,
            clock=clock,
            max_attempts=max_attempts,
            kill_switch=lambda: True,
        )
    else:
        run = attribute(
            case,
            reasoning,
            policy=policy,
            budget=budget,
            fallback=fallback,
            corrections=corrections,
            clock=clock,
            max_attempts=max_attempts,
            extra_context={"tool_results": tool_results},
            kill_switch=kill,
            call=lambda r, c: call_cancellable(r, c, kill, poll_s),
        )
    offset = len(trajectory)
    for t in run.trajectory:
        t["n"] += offset
    trajectory += run.trajectory
    raw_outputs += run.raw_outputs

    # 3. verifier-as-critic: only on a model's own proposal
    verifier: list[dict[str, Any]] = []
    p = run.proposal
    if "verifier" in roles and p.ai and not any(t["stop_reason"] in ("kill_switch", "budget") for t in trajectory):
        ctx = {
            **build_context(
                case,
                role="verifier",
                flagged=flag_injections(case),
                corrections=corrections,
                budget=budget.remaining(clock()),
            ),
            "role": "verifier",
            "task": VERIFIER_TASK,
            "tool_results": tool_results,
            "proposal": {
                "declined": p.declined,
                "top": p.candidates[:2],
                "ruled_out": p.ruled_out[:6],
                "question": p.question,
            },
        }
        t, result, stop = _role_step(
            case,
            reasoning,
            ctx,
            "verifier",
            policy=policy,
            budget=budget,
            kill=kill,
            clock=clock,
            poll_s=poll_s,
            n=len(trajectory) + 1,
            raw_outputs=raw_outputs,
        )
        verifier.append(t)
        if isinstance(result, ValidStep):
            gap = result.step.get("step") == "ask_operator"
            p.critic = {
                "verdict": "gap" if gap else "ok",
                "summary": (result.step.get("summary") or "")[:280],
                "question": (result.step.get("question") or "")[:400] or None,
                "adapter": t["adapter"],
                "label": "model critique; a human reviews the proposal either way",
            }
        elif isinstance(result, Rejection):
            events.append(
                {
                    "type": "guard_rejected",
                    "layer": result.layer,
                    "reason": result.reason,
                    "adapter": t["adapter"],
                    "role": "verifier",
                }
            )
            t["stop_reason"] = "rejected_final"
        elif stop == "budget":
            events.append({"type": "agent_budget_exceeded", "reason": t["summary"], "phase": "verifier"})
    trajectory += verifier

    # events: triage steps, then the attribution turn (its own agent_step events renumbered), then the verifier
    att_events = []
    for e in run.events:
        if e.get("type") == "agent_step":
            e = {**e, "n": e["n"] + offset}
        att_events.append(e)
    all_events = (
        [{"type": "agent_step", **t} for t in trajectory[:offset]]
        + events
        + att_events
        + [{"type": "agent_step", **t} for t in verifier]
    )
    return AttributionRun(
        proposal=p,
        trajectory=trajectory,
        events=all_events,
        accepted=run.accepted,
        rejection=run.rejection,
        fallback_used=run.fallback_used,
        actions=[],
        context_digest=run.context_digest,
        raw_outputs=raw_outputs,
        context_corrections=run.context_corrections,
    )
