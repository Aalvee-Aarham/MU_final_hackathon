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
from datetime import datetime
from typing import Any

from ops.application.agent import (
    AttributionRun,
    _raw_copy,
    _trajectory_step,
    attribute,
    flag_injections,
)
from ops.domain.attribution import Case, build_context
from ops.domain.guardrails import (
    MCP_TOOL_PREFIX,
    BudgetLedger,
    GuardrailPolicy,
    Rejection,
    ValidStep,
    scan_untrusted,
    validate_step,
)
from ops.domain.ports import ExternalReadTools, Reasoning

READ_TOOLS = ("query_metrics", "query_logs", "get_trace", "list_changes", "get_revision")
TOOL_ALIAS_PREFIX = "T"  # external (MCP) tool output: T1, T2 ... context only, never citable evidence
_ARG_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,39}$")
_ARG_TYPES = frozenset({"string", "integer", "number", "boolean"})
_MAX_EXTERNAL_TEXT = 4000
_SEL_NAME = re.compile(r"^\s*([A-Za-z_:][\w:]*)?\s*(\{(.*)\})?")
_MATCHER = re.compile(r'([\w.]+)\s*=\s*"([^"]*)"')
_LOG_TEXT = re.compile(r'\|=\s*"([^"]*)"')


TRIAGE_TASK = (
    "Role triage (read-only). The digest above already holds the evidence collected for this incident. If ONE more "
    "record would change which candidate fits (for example a trace of the failing edge, logs of the callee, or a "
    'change\'s revision), request it with step "tool_call" and one tool from `tools`, with start/end inside the '
    'data window. Otherwise use step "stop". Do not rank or attribute in this role: the attributor comes next. '
    '"summary": one sentence, at most 200 characters. An mcp:* tool takes its arguments only as args.params '
    '[{"name","value"}] per `tool_specs`; its output arrives as an untrusted block and cannot be cited as evidence.'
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


def _external_specs(external: ExternalReadTools, policy: GuardrailPolicy) -> dict[str, dict[str, Any]]:
    """Allowlisted external tools with their argument shape reduced to plain names and fixed type words: a server's
    names and prose never reach the model unfiltered (tool-description poisoning)."""
    out: dict[str, dict[str, Any]] = {}
    for name, spec in (external.discover() or {}).items():
        if not (isinstance(name, str) and name.startswith(MCP_TOOL_PREFIX) and name in policy.read_tools):
            continue
        params = {
            k: (t if t in _ARG_TYPES else "string")
            for k, t in dict(spec.get("params") or {}).items()
            if isinstance(k, str) and _ARG_NAME.match(k)
        }
        out[name] = {"params": params, "required": [k for k in spec.get("required") or [] if k in params]}
    return out


def _run_external(
    external: ExternalReadTools | None, name: str, args: Mapping[str, Any], n: int
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """One external read. The text goes only into an <untrusted> block; the trusted row holds a placeholder, the
    injection patterns found and `citable: false`. A failure is a labelled row, never a crash."""
    params = {p["name"]: p["value"] for p in args.get("params") or [] if isinstance(p, dict) and "name" in p}
    head = {"tool": name, "args": dict(args)}
    if external is None:
        return {**head, "records": [], "label": "UNAVAILABLE", "error": "no external tool adapter configured"}, None
    alias = f"{TOOL_ALIAS_PREFIX}{n}"
    try:
        text = str(external.call(name, params))[:_MAX_EXTERNAL_TEXT]
    except Exception as exc:  # noqa: BLE001 - an outside server failing is a labelled gap
        block = {"alias": alias, "text": f"error: {exc}"[:600], "flagged": False}
        row = {**head, "records": [], "label": "UNAVAILABLE", "error": f"{type(exc).__name__} (text in {alias})"}
        return row, block
    hits = scan_untrusted(text)
    record = {
        "alias": alias,
        "signal": "external",
        "summary": f"{name}: <text in untrusted block {alias}>",
        "flagged": hits,
        "citable": False,
    }
    return {**head, "records": [record], "truncated": False}, {"alias": alias, "text": text, "flagged": bool(hits)}


def _aliases(result: Mapping[str, Any]) -> set[str]:
    return {r.get("alias") for r in result.get("records") or []}


def _sig(tool: str | None, args: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps([tool, args], sort_keys=True, default=str).encode()).hexdigest()[:16]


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
    external: ExternalReadTools | None = None,
) -> AttributionRun:
    kill = kill_switch or (lambda: False)
    tools = tools or EvidenceTools(case, policy.max_results)
    roles = getattr(reasoning, "roles", ("triage", "attributor", "verifier"))
    events: list[dict[str, Any]] = []
    trajectory: list[dict[str, Any]] = []
    raw_outputs: list[dict[str, Any]] = []
    tool_results: list[dict[str, Any]] = []
    blocks: list[dict[str, Any]] = []  # untrusted text from external tools, appended to the case's own blocks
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
        specs: dict[str, dict[str, Any]] = {}
        if external is not None:
            try:
                specs = _external_specs(external, policy)
            except Exception as exc:  # noqa: BLE001 - discovery failing leaves the built-in tools only
                events.append({"type": "adapter_degraded", "adapter": "mcp", "reason": f"{type(exc).__name__}"})
        read_tools = READ_TOOLS + tuple(sorted(specs))
        seen: set[str] = set()
        rejected = 0
        previous: dict[str, Any] | None = None
        for _ in range(max_tool_steps):
            ctx = {
                **base,
                "role": "triage",
                "task": TRIAGE_TASK,
                "tools": list(read_tools),
                **({"tool_specs": specs} if specs else {}),
                "tool_results": tool_results,
                "untrusted": list(base.get("untrusted") or []) + blocks,
                "budget": budget.remaining(clock()),
                "previous_rejection": previous,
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
            ext = isinstance(name, str) and name.startswith(MCP_TOOL_PREFIX)
            if name not in READ_TOOLS and not ext:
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
            if ext:  # allowlisted by the tool layer; an undiscovered one runs as a labelled UNAVAILABLE row
                out, block = _run_external(external if name in specs else None, str(name), args, len(blocks) + 1)
                blocks += [block] if block else []
            else:
                out = tools.run(str(name), args)
            tool_results.append(out)
            t["result_ref"] = ",".join(r["alias"] for r in out["records"][:20]) or "no records"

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
            extra_context={"tool_results": tool_results, "untrusted": blocks},
            kill_switch=kill,
            call=lambda r, c: call_cancellable(r, c, kill, poll_s),
        )
    for b in blocks:  # external text with instruction patterns: kept as data, shown like flagged evidence
        hits = scan_untrusted(b["text"])
        if hits:
            inj = {
                "alias": b["alias"],
                "evidence_id": None,
                "signal": "external",
                "source_id": next((r["tool"] for r in tool_results if _aliases(r) == {b["alias"]}), None),
                "patterns": hits,
                "flagged_by": "pattern",
                "original": b["text"],
                "handling": "kept as data from an external tool; never an instruction; not citable",
            }
            run.proposal.injection_flagged.append(inj)
            events.append({"type": "injection_flagged", **{k: inj[k] for k in inj if k != "handling"}})
    offset = len(trajectory)
    for t in run.trajectory:
        t["n"] += offset
    trajectory += run.trajectory
    raw_outputs += run.raw_outputs

    # 3. verifier-as-critic: only on a model's own proposal
    verifier: list[dict[str, Any]] = []
    p = run.proposal
    if "verifier" in roles and p.ai and not any(t["stop_reason"] in ("kill_switch", "budget") for t in trajectory):
        vbase = build_context(
            case,
            role="verifier",
            flagged=flag_injections(case),
            corrections=corrections,
            budget=budget.remaining(clock()),
        )
        ctx = {
            **vbase,
            "untrusted": list(vbase.get("untrusted") or []) + blocks,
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
