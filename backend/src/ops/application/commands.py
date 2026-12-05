"""IncidentCommand: the one way state changes (R5, plan.md §7.2, D13, D14).

Every mutating command runs the statement §12 order: (1) fields and types, (2) identifier resolution, (3) idempotency,
(4) authorisation and approval, (5) state preconditions. A command appends its events, outbox rows, idempotency
settlement and projection in ONE transaction. Nothing executes here: an accepted action is only an outbox row that
the worker (stream 3B) picks up, re-checks and performs.

A refusal after step 2 is recorded as `action_refused` in its own transaction, so the refused command never consumes
its idempotency key: the operator can retry the same key once the reason (e.g. a missing approval) is resolved.
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, ClassVar

from ops.domain import capabilities as cap
from ops.domain import facts, guards, ladder, lifecycle
from ops.domain.capabilities import Actor
from ops.domain.errors import ConcurrencyConflict, DomainError
from ops.domain.incident import fold
from ops.domain.lifecycle import Status
from ops.domain.plan import Plan, plan_from_dict, sha256
from ops.domain.policy import Policy, level_rank
from ops.domain.ports import Clock, Transaction, TransactionalStore

SEVERITIES = ("SEV-1", "SEV-2", "SEV-3", "UNATTRIBUTED")
CONTROL_STREAM = "control:global"
CONTROL_FLAGS = ("agent_runaway", "llm_slow_ms", "shadow_mode")
_NOT_RECORDED = frozenset({"VALIDATION_ERROR", "NOT_FOUND", "DEGRADED_DEPENDENCY"})


@dataclass(frozen=True, slots=True)
class Result:
    status_code: int
    body: dict[str, Any]
    replayed: bool = False


@dataclass
class _Outcome:
    events: list[dict[str, Any]] = field(default_factory=list)
    outbox: list[dict[str, Any]] = field(default_factory=list)
    body: dict[str, Any] = field(default_factory=dict)
    status_code: int = 200
    key_status: str = "applied"
    extra_streams: list[tuple[str, list[dict[str, Any]]]] = field(default_factory=list)


class _Replayed(Exception):
    def __init__(self, result: Result) -> None:
        super().__init__("replayed")
        self.result = result


class _Gate:
    """Step 3 of the validation order. Handlers call gate() after resolving identifiers (step 2) and before
    authorisation (step 4). Same key + same payload: append `action_replayed` and return the original result (200).
    Same key + different payload: 409 IDEMPOTENCY_KEY_REUSED."""

    def __init__(
        self,
        svc: CommandService,
        tx: Transaction,
        stream: str,
        state: dict[str, Any],
        cmd: Mapping[str, Any],
        actor: Actor,
        key: str | None,
    ) -> None:
        self.svc, self.tx, self.stream, self.state, self.cmd, self.actor, self.key = (
            svc,
            tx,
            stream,
            state,
            cmd,
            actor,
            key,
        )
        self.scope = f"incident:{state['incident_id']}:{cmd['type']}"
        self.digest = sha256({k: v for k, v in cmd.items() if k != "idempotency_key"})
        self.called = False

    def __call__(self) -> None:
        if self.called or self.key is None:
            return
        self.called = True
        prior = self.tx.claim_key(self.scope, self.key, self.digest)
        if prior is None:
            return
        if prior["digest"] != self.digest:
            raise DomainError(
                "IDEMPOTENCY_KEY_REUSED",
                f"idempotency key {self.key} was already used with another payload",
                "Use a new key for a different request; the original request is unchanged.",
            )
        svc, state = self.svc, self.state
        ev = svc._event(
            state,
            "action_replayed",
            self.actor,
            {"idempotency_key": self.key, "command": self.cmd["type"], "original_status": prior["status"]},
        )
        svc._commit(self.tx, self.stream, state, _Outcome(events=[ev]))
        raise _Replayed(
            Result(200, {"replayed": True, "status": prior["status"], "original": prior.get("result")}, replayed=True)
        )


def stream_of(incident_id: str) -> str:
    return f"incident:{incident_id}"


def _bad(message: str, detail: str = "") -> DomainError:
    return DomainError("VALIDATION_ERROR", message, detail)


def _need(cmd: Mapping[str, Any], name: str, kind: type | tuple[type, ...] = str) -> Any:
    value = cmd.get(name)
    if value is None or (isinstance(value, str) and not value.strip()):
        raise _bad(f"field '{name}' is required")
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise _bad(f"field '{name}' has the wrong type", f"expected {kind}")
    return value


def _opt(cmd: Mapping[str, Any], name: str, kind: type | tuple[type, ...] = str) -> Any:
    value = cmd.get(name)
    if value is not None and not isinstance(value, kind):
        raise _bad(f"field '{name}' has the wrong type", f"expected {kind}")
    return value


class CommandService:
    def __init__(
        self,
        store: TransactionalStore,
        clock: Clock,
        policy: Policy,
        publish: Callable[[Sequence[Mapping[str, Any]]], None] | None = None,
        new_id: Callable[[], str] = lambda: uuid.uuid4().hex,
    ) -> None:
        self.store, self.clock, self.policy = store, clock, policy
        self._publish = publish or (lambda events: None)
        self._new_id = new_id

    # ---- entry point ------------------------------------------------------------------------------------------

    _HANDLERS: ClassVar[Mapping[str, str]] = {
        "open_incident": "_open_incident",
        "propose_attribution": "_propose_attribution",
        "review_attribution": "_review_attribution",
        "observe_change": "_observe_change",
        "propose_plan": "_propose_plan",
        "approve": "_approve",
        "execute": "_execute",
        "record_execution": "_record_execution",
        "record_verification": "_record_verification",
        "return_to_planning": "_return_to_planning",
        "close": "_close",
        "reopen": "_reopen",
        "escalate": "_escalate",
        "resume": "_resume",
        "change_severity": "_change_severity",
        "set_autonomy": "_set_autonomy",
        "takeover": "_takeover",
        "expire_approval": "_expire_approval",
        "record_saga_step": "_record_saga_step",
        "review_pr": "_review_pr",
    }

    def dispatch(self, command: Mapping[str, Any], actor: Actor) -> Result:
        kind = command.get("type")
        if kind == "set_kill_switch":
            return self._control(command, actor, "kill_switch")
        if kind == "set_control_flag":
            return self._control(command, actor, "flag")
        if kind not in self._HANDLERS:
            raise _bad(f"unknown command type {kind!r}")
        handler = getattr(self, self._HANDLERS[kind])
        if kind == "open_incident":
            return self._run(
                command,
                actor,
                handler,
                incident_id=command.get("incident_id") or f"INC-{self._new_id()[:8]}",
                creating=True,
            )
        incident_id = _need(command, "incident_id")
        if kind != "expire_approval":
            self.expire_if_due(incident_id)
        return self._run(command, actor, handler, incident_id=incident_id, creating=False)

    def _run(
        self,
        cmd: Mapping[str, Any],
        actor: Actor,
        handler: Callable[..., _Outcome],
        *,
        incident_id: str,
        creating: bool,
    ) -> Result:
        key = _opt(cmd, "idempotency_key")
        stream = stream_of(incident_id)
        last_error: ConcurrencyConflict | None = None
        for _attempt in range(3):
            try:
                with self.store.transaction() as tx:
                    events = list(tx.load(stream))
                    if creating and events:
                        raise DomainError(
                            "INVALID_TRANSITION",
                            f"incident {incident_id} already exists",
                            "Open a new incident or link a recurrence.",
                        )
                    if not creating and not events:
                        raise DomainError(
                            "NOT_FOUND", f"incident {incident_id!r} not found", "No other incident is substituted."
                        )
                    state = fold(incident_id, events)
                    gate = _Gate(self, tx, stream, state, cmd, actor, key)
                    try:
                        out = handler(tx, state, cmd, actor, gate)
                        gate()  # a handler that resolves no IDs still claims its key before committing
                    except _Replayed as replay:
                        result = replay.result  # caught inside the transaction: the replay event commits
                        break
                    self._commit(tx, stream, state, out)
                    if key is not None:
                        tx.settle_key(gate.scope, key, out.key_status, out.body)
                    result = Result(out.status_code, out.body)
                self._publish(out.events)
                break
            except ConcurrencyConflict as exc:
                last_error = exc
                continue
            except DomainError as exc:
                if not creating and exc.code not in _NOT_RECORDED and cmd.get("type") != "expire_approval":
                    self._record_refusal(incident_id, cmd, actor, exc)
                raise
        else:
            raise DomainError(
                "INVALID_TRANSITION", "the incident changed concurrently; retry the command", str(last_error)
            ) from last_error
        return result

    def _commit(self, tx: Transaction, stream: str, state: dict[str, Any], out: _Outcome) -> None:
        if out.events:
            tx.append(stream, state["version"], out.events, out.outbox)
        for other_stream, evs in out.extra_streams:
            tx.append(other_stream, tx.version(other_stream), evs)
            other_id = other_stream.removeprefix("incident:")
            other = fold(other_id, tx.load(other_stream))
            tx.save_projection(other_id, other["status"], other["severity"], other, other["version"])
        new_state = fold(state["incident_id"], tx.load(stream))
        tx.save_projection(
            state["incident_id"], new_state["status"], new_state["severity"], new_state, new_state["version"]
        )

    def _record_refusal(self, incident_id: str, cmd: Mapping[str, Any], actor: Actor, exc: DomainError) -> None:
        """Persist every refusal, even though the state is unchanged (plan.md §7.2)."""
        for _attempt in range(3):
            try:
                with self.store.transaction() as tx:
                    stream = stream_of(incident_id)
                    state = fold(incident_id, tx.load(stream))
                    ev = self._event(
                        state,
                        "action_refused",
                        actor,
                        {
                            "code": exc.code,
                            "message": exc.message,
                            "detail": exc.detail,
                            "command": cmd.get("type"),
                            "idempotency_key": cmd.get("idempotency_key"),
                        },
                    )
                    self._commit(tx, stream, state, _Outcome(events=[ev]))
                return
            except ConcurrencyConflict:
                continue

    # ---- helpers ---------------------------------------------------------------------------------------------

    def decision_now(self, state: Mapping[str, Any]) -> datetime:
        """The incident's decision clock (D6): its decision time plus replay-clock time elapsed since it opened."""
        start = facts.require_time(state["decision_time"], "decision_time")
        opened = facts.require_time(state["opened_at"], "opened_at")
        return start + (self.clock.now() - opened)

    def _event(
        self,
        state: Mapping[str, Any] | None,
        type_: str,
        actor: Actor,
        payload: Mapping[str, Any],
        *,
        at: datetime | None = None,
        frm: str | None = None,
        to: str | None = None,
    ) -> dict[str, Any]:
        when = at or (self.decision_now(state) if state and state.get("decision_time") else self.clock.now())
        body = dict(payload)
        if to is not None:
            body.update({"from": frm, "to": to})
        return {
            "event_id": str(uuid.uuid4()),
            "type": type_,
            "actor": actor.id,
            "role": actor.role,
            "occurred_at": when.isoformat(),
            "payload": body,
        }

    @staticmethod
    def _transition(state: Mapping[str, Any], *targets: Status, **flags: bool) -> list[tuple[str, str]]:
        """Check a path of transitions and return the (from, to) hops. Raises INVALID_TRANSITION."""
        hops, cur = [], Status(state["status"])
        for tgt in targets:
            lifecycle.check(cur, tgt, **flags)
            hops.append((cur.value, tgt.value))
            cur = tgt
        return hops

    def _candidate(self, state: Mapping[str, Any]) -> facts.Candidate | None:
        c = state["attribution"]["confirmed"]
        return facts.Candidate.from_mapping(c) if c else None

    def _plan(self, state: Mapping[str, Any]) -> Plan | None:
        return plan_from_dict(state["plan"]) if state.get("plan") else None

    def _kill_switch(self, tx: Transaction) -> bool:
        row = tx.read_control("kill_switch")
        if row is None:
            return False
        return bool((row.get("value") or {}).get("on"))

    def _shadow(self, tx: Transaction) -> bool:
        row = tx.read_control("shadow_mode")
        return bool(row and (row.get("value") or {}).get("value") is True)

    def _guard_context(
        self, tx: Transaction, state: Mapping[str, Any], plan: Plan, action_id: str, quota_remaining: int | None = None
    ) -> guards.GuardContext:
        action = plan.action(action_id)
        assert action is not None
        candidate = self._candidate(state)
        ctx = state["context"]
        approvals = [
            guards.Approval(
                a["approval_id"],
                a["approver"],
                a["role"],
                a["plan_digest"],
                a.get("action_id"),
                facts.require_time(a["granted_at"], "granted_at"),
            )
            for a in state["approvals"]
        ]
        executed = {e["action_digest"]: e["idempotency_key"] for e in state["executions"].values()}
        return guards.GuardContext(
            now=self.decision_now(state),
            action=action,
            plan_digest=plan.digest,
            target_changes=facts.target_changes(candidate, state["observed_changes"]),
            controllers=facts.controllers(ctx),
            sync_windows=facts.sync_windows(ctx),
            kill_switch=self._kill_switch(tx),
            shadow=self._shadow(tx),
            autonomy=state["autonomy"],
            quota_remaining=quota_remaining,
            executed_digests=executed,
            approvals=approvals,
            policy=self.policy,
        )

    def _evaluate(self, tx: Transaction, state: Mapping[str, Any], plan: Plan) -> tuple[list[dict[str, Any]], str]:
        results, combined = [], guards.ALLOWED
        rank = [guards.ALLOWED, guards.AWAITING_APPROVAL, guards.HELD, guards.REFUSED]
        for a in plan.actions:
            rs = guards.evaluate(self._guard_context(tx, state, plan, a.action_id))
            c = guards.combine(rs)
            combined = max(combined, c, key=rank.index)
            results.append({"action_id": a.action_id, "combined": c, "results": [r.to_dict() for r in rs]})
        return results, combined

    # ---- incident creation and attribution (R2 confirm) -------------------------------------------------------

    def _open_incident(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        service = _need(cmd, "service")
        severity = _opt(cmd, "severity")
        if severity is not None and severity not in SEVERITIES:
            raise _bad(f"severity must be one of {SEVERITIES}")
        window = _opt(cmd, "window", dict) or {}
        decision_time = cmd.get("decision_time") or window.get("end")
        try:
            dt = facts.require_time(decision_time, "decision_time (or window.end)")
            context = _opt(cmd, "context", dict) or {}
            facts.controllers(context), facts.sync_windows(context)
        except (ValueError, KeyError, TypeError) as exc:
            raise _bad("invalid incident facts", str(exc)) from exc
        autonomy = _opt(cmd, "autonomy") or self.policy.default_autonomy
        if level_rank(autonomy) > level_rank(self.policy.max_operator_autonomy):
            raise _bad(f"autonomy above the policy cap {self.policy.max_operator_autonomy}")
        recurrence_of = _opt(cmd, "recurrence_of")
        if recurrence_of and not list(tx.load(stream_of(recurrence_of))):
            raise DomainError("NOT_FOUND", f"incident {recurrence_of!r} not found", "recurrence_of must exist.")
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "open_incident")
        out = _Outcome(status_code=201, body={"incident_id": state["incident_id"]})
        payload = {
            "incident_id": state["incident_id"],
            "service": service,
            "severity": severity,
            "window": window,
            "decision_time": dt.isoformat(),
            "opened_at": self.clock.now().isoformat(),
            "context": context,
            "run_id": _opt(cmd, "run_id"),
            "recurrence_of": recurrence_of,
            "autonomy": autonomy,
        }
        out.events.append(
            self._event(None, "incident_detected", actor, payload, at=dt, frm=None, to=Status.DETECTED.value)
        )
        if recurrence_of:
            out.events.append(
                self._event(None, "recurrence_linked", actor, {"previous_incident_id": recurrence_of}, at=dt)
            )
            out.extra_streams.append(
                (
                    stream_of(recurrence_of),
                    [self._event(None, "recurrence_linked", actor, {"new_incident_id": state["incident_id"]}, at=dt)],
                )
            )
        return out

    def _propose_attribution(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        decision = _need(cmd, "decision")
        if decision not in ("propose", "decline"):
            raise _bad("decision must be propose or decline")
        candidates = _opt(cmd, "candidates", list) or []
        try:
            parsed = [facts.Candidate.from_mapping(c) for c in candidates]
        except (ValueError, KeyError, TypeError) as exc:
            raise _bad("invalid candidate", str(exc)) from exc
        if decision == "propose" and not parsed:
            raise _bad("a proposal needs at least one candidate")
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "propose_attribution")
        status = Status(state["status"])
        path = [Status.ATTRIBUTING] if status is not Status.ATTRIBUTING else []
        if decision == "decline":
            path.append(Status.NEEDS_REVIEW)
        hops = self._transition(state, *path)
        out = _Outcome(body={"incident_id": state["incident_id"]})
        if decision == "propose":
            frm, to = hops[-1] if hops else (status.value, status.value)
            out.events.append(
                self._event(
                    state,
                    "cause_attributed",
                    actor,
                    {"candidates": candidates},
                    frm=frm if hops else None,
                    to=to if hops else None,
                )
            )
        else:
            for frm, to in hops[:-1]:
                out.events.append(self._event(state, "stage_started", actor, {"stage": "attribute"}, frm=frm, to=to))
            frm, to = hops[-1]
            out.events.append(
                self._event(
                    state,
                    "cause_declined",
                    actor,
                    # the analyzer's ranked candidates ride along so a human can review one; the agent still declined
                    {"reason": cmd.get("reason"), "missing": cmd.get("missing") or [], "candidates": candidates},
                    frm=frm,
                    to=to,
                )
            )
        out.body["status"] = hops[-1][1] if hops else status.value
        return out

    def _review_attribution(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        decision = _need(cmd, "decision")
        if decision not in ("confirm", "correct", "decline"):
            raise _bad("decision must be confirm, correct or decline")
        rationale = _opt(cmd, "rationale")
        proposed = {c["candidate_id"]: c for p in state["attribution"]["proposals"] for c in p["candidates"]}
        chosen: dict[str, Any] | None = None
        if decision == "confirm":
            cid = _need(cmd, "candidate_id")
            if cid not in proposed:  # step 2: never substitute another candidate
                raise DomainError(
                    "NOT_FOUND",
                    f"candidate {cid!r} not found in the proposals",
                    f"Known candidates: {', '.join(sorted(proposed)) or 'none'}.",
                )
            chosen = proposed[cid]
        elif decision == "correct":
            if not rationale:
                raise _bad("a correction needs a rationale")
            chosen = _need(cmd, "candidate", dict)
            try:
                corrected = facts.Candidate.from_mapping(chosen)
            except (ValueError, KeyError, TypeError) as exc:
                raise _bad("invalid corrected candidate", str(exc)) from exc
            # A human-built cause (e.g. on a declined proposal with no candidates) must name a mechanism the ladder
            # knows, and may only cite evidence this incident actually collected.
            if corrected.mechanism not in self.policy.mechanisms:
                raise _bad(
                    f"unknown mechanism {corrected.mechanism!r}",
                    f"Known mechanisms (config/policy.yaml): {', '.join(sorted(self.policy.mechanisms))}.",
                )
            known = {r["alias"] for r in (state.get("evidence") or {}).get("records") or []}
            if known and (unknown_refs := sorted(set(corrected.evidence_refs) - known)):
                raise _bad(
                    f"evidence {', '.join(unknown_refs)} was not collected for this incident",
                    f"Collected evidence: {', '.join(sorted(known))}.",
                )
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "review_attribution", service=state["service"])
        out = _Outcome(body={"incident_id": state["incident_id"]})
        if decision == "decline":
            ((frm, to),) = self._transition(state, Status.NEEDS_REVIEW)
            out.events.append(
                self._event(
                    state,
                    "cause_declined",
                    actor,
                    {"reason": rationale, "missing": cmd.get("missing") or []},
                    frm=frm,
                    to=to,
                )
            )
            out.body["status"] = to
            return out
        assert chosen is not None
        cand = facts.Candidate.from_mapping(chosen)
        if not cand.evidence_refs or not cand.ruled_out:
            raise _bad("a confirmed cause needs cited evidence and at least one ruled-out alternative (R2)")
        path = [Status.ATTRIBUTED] if state["status"] == Status.ATTRIBUTING else [Status.ATTRIBUTING, Status.ATTRIBUTED]
        hops = self._transition(state, *path)
        for frm, to in hops[:-1]:
            out.events.append(
                self._event(state, "stage_started", actor, {"stage": "attribute", "reason": "review"}, frm=frm, to=to)
            )
        frm, to = hops[-1]
        if decision == "confirm":
            out.events.append(
                self._event(
                    state, "attribution_confirmed", actor, {"candidate": chosen, "rationale": rationale}, frm=frm, to=to
                )
            )
        else:
            before = state["attribution"]["confirmed"] or next(iter(proposed.values()), None)
            correction_id = f"COR-{self._new_id()[:8]}"
            ctx = state["context"]
            change = cand.changes[0] if cand.changes else None
            key = {
                "mechanism": cand.mechanism,
                "protocol": chosen.get("protocol") or ctx.get("protocol"),
                "reporter": chosen.get("reporter"),
                "ownership": "gitops" if any(c.owns(cand.target) for c in facts.controllers(ctx)) else "direct",
                "field_path": change.field if change else None,
            }
            tx.save_correction(
                {
                    "id": correction_id,
                    "key": key,
                    "incident_id": state["incident_id"],
                    "before": before,
                    "after": chosen,
                    "rationale": rationale,
                    "actor": actor.id,
                    "created_at": self.decision_now(state).isoformat(),
                    "version": 1,
                    "active": True,
                }
            )
            out.events.append(
                self._event(
                    state,
                    "human_corrected",
                    actor,
                    {
                        "before": before,
                        "candidate": chosen,
                        "rationale": rationale,
                        "correction_id": correction_id,
                        "key": key,
                    },
                    frm=frm,
                    to=to,
                )
            )
            out.body["correction_id"] = correction_id
        out.body["status"] = to
        return out

    def _observe_change(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        change = _need(cmd, "change", dict)
        try:
            facts.ChangeFact.from_mapping(change)
        except (ValueError, KeyError, TypeError) as exc:
            raise _bad("invalid change", str(exc)) from exc
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "observe_change")
        out = _Outcome()
        out.events.append(self._event(state, "change_observed", actor, {"change": change}))
        return out

    # ---- planning and approval (R4) ----------------------------------------------------------------------------

    def _propose_plan(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        rung = _opt(cmd, "rung")
        base_plan_id = _opt(cmd, "base_plan_id")
        edits = _opt(cmd, "edits", list)
        if rung is not None and rung not in {r.name for r in self.policy.ladder}:
            raise _bad(f"unknown rung {rung!r}", f"Ladder: {', '.join(r.name for r in self.policy.ladder)}.")
        if edits is not None and base_plan_id is None:
            raise _bad("edits need base_plan_id")
        current = self._plan(state)
        if base_plan_id is not None and (current is None or current.plan_id != base_plan_id):
            known = {p["plan_id"] for p in state["plans"]}
            if base_plan_id not in known:
                raise DomainError("NOT_FOUND", f"plan {base_plan_id!r} not found")
        candidate = self._candidate(state)
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "edit_plan" if edits is not None else "propose_plan")
        if base_plan_id is not None and current is not None and current.plan_id != base_plan_id:
            raise DomainError(
                "PLAN_SUPERSEDED",
                f"plan {base_plan_id} was replaced by {current.plan_id}",
                f"Edit the current plan (digest {current.digest[:12]}).",
            )
        if candidate is None:
            raise DomainError(
                "INVALID_TRANSITION",
                "no confirmed attribution to plan from",
                f"Incident is {state['status']}. Confirm or correct the cause first.",
            )
        status = Status(state["status"])
        if status not in (Status.ATTRIBUTED, Status.PLANNING, Status.AWAITING_APPROVAL):
            raise DomainError(
                "INVALID_TRANSITION",
                f"cannot plan while {status}",
                f"Incident stays {status}. Planning is allowed from ATTRIBUTED, PLANNING or "
                "AWAITING_APPROVAL (ESCALATED needs a human resume first).",
            )
        version = (max((p["version"] for p in state["plans"]), default=0)) + 1
        plan_id = f"{state['incident_id']}:plan{version}"
        try:
            if edits is not None:
                assert current is not None
                plan = current.edited(plan_id, edits, actor.id)
            else:
                last = state["verifications"][-1] if state["verifications"] else None
                if rung is None and last and last.get("route") == "replan_load_shed" and state["verification"] is None:
                    # The cause is already removed and the overload persists: plan as a retry storm (load shed),
                    # never a second revert of the same cause (plan.md §8.8, scenario M).
                    candidate = dataclasses.replace(candidate, mechanism="retry_storm")
                plan = ladder.propose(state["incident_id"], plan_id, version, candidate, self.policy, actor.id, rung)
        except KeyError as exc:
            raise DomainError("NOT_FOUND", f"plan edit names an unknown action or field: {exc}") from exc
        results, combined = self._evaluate(tx, state, plan)
        plan_doc = plan.to_dict()
        out = _Outcome(status_code=201)
        hops = self._transition(state, Status.PLANNING) if status is Status.ATTRIBUTED else []
        frm, to = hops[0] if hops else (None, None)
        kind = "plan_edited" if edits is not None else "plan_proposed"
        extra = (
            {"previous_plan_id": current.plan_id, "previous_digest": current.digest}
            if edits is not None and current
            else {}
        )
        out.events.append(
            self._event(
                state,
                kind,
                actor,
                {"plan": plan_doc, "guard_results": results, "combined": combined, **extra},
                frm=frm,
                to=to,
            )
        )
        cur_status = to or status.value
        offers = sorted({r["offer"] for a in results for r in a["results"] if r["offer"]})
        if combined == guards.AWAITING_APPROVAL:
            role = guards.approver_role(plan.actions[0], facts.controllers(state["context"]), self.policy)
            reasons = [
                r["reason"]
                for a in results
                for r in a["results"]
                if r["outcome"] == guards.NEEDS_APPROVAL and r["guard"] != "approval"
            ]
            expires = self.decision_now(state) + timedelta(minutes=self.policy.approval_timeout_minutes)
            nxt = None if cur_status == Status.AWAITING_APPROVAL else Status.AWAITING_APPROVAL.value
            if nxt:
                lifecycle.check(Status(cur_status), Status.AWAITING_APPROVAL)
            out.events.append(
                self._event(
                    state,
                    "approval_requested",
                    actor,
                    {
                        "plan_id": plan.plan_id,
                        "plan_digest": plan.digest,
                        "approver_role": role,
                        "reasons": reasons,
                        "expires_at": expires.isoformat(),
                    },
                    frm=cur_status if nxt else None,
                    to=nxt,
                )
            )
            cur_status = nxt or cur_status
        elif combined == guards.REFUSED:
            refusals = [r for a in results for r in a["results"] if r["outcome"] == guards.REFUSE]
            out.events.append(
                self._event(
                    state,
                    "guard_rejected",
                    actor,
                    {
                        "code": "CONTROLLER_CONFLICT"
                        if any(r["guard"] == "self_heal_ownership" for r in refusals)
                        else "POLICY_REFUSED",
                        "message": "; ".join(r["reason"] for r in refusals),
                        "offers": offers,
                        "command": "propose_plan",
                    },
                )
            )
            if not offers and Status(cur_status) in (Status.PLANNING, Status.AWAITING_APPROVAL):
                lifecycle.check(Status(cur_status), Status.ESCALATED)
                out.events.append(
                    self._event(
                        state,
                        "incident_escalated",
                        actor,
                        {"reason": "every planned action was refused and no alternative rung is offered"},
                        frm=cur_status,
                        to=Status.ESCALATED.value,
                    )
                )
                cur_status = Status.ESCALATED.value
        out.body = {
            "plan_id": plan.plan_id,
            "version": plan.version,
            "digest": plan.digest,
            "combined": combined,
            "status": cur_status,
            "offers": offers,
            "guard_results": results,
        }
        return out

    def _approve(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        digest = _need(cmd, "plan_digest")
        decision = _opt(cmd, "decision") or "approve"
        if decision not in ("approve", "reject", "escalate"):
            raise _bad("decision must be approve, reject or escalate")
        action_id = _opt(cmd, "action_id")
        rationale = _opt(cmd, "rationale")
        plan = self._plan(state)
        known = {p["digest"]: p for p in state["plans"]}
        if plan is None or digest not in known:
            raise DomainError("NOT_FOUND", f"plan digest {digest[:12]}… not found for this incident")
        if action_id is not None and plan.action(action_id) is None:
            raise DomainError("NOT_FOUND", f"action {action_id!r} not found in the current plan")
        gate()  # step 3: idempotency, after identifier resolution
        role = guards.approver_role(plan.actions[0], facts.controllers(state["context"]), self.policy)
        if actor.role == "agent":
            raise DomainError(
                "FORBIDDEN_ROLE",
                "the agent can never approve",
                f"Capability 'approve' for this plan is held by: {role}.",
            )
        cap.require(actor, "approve_mesh" if role == self.policy.mesh_approver_role else "approve_other")
        if decision == "approve" and not rationale:
            raise _bad("an approval needs a rationale")
        if digest != plan.digest:
            raise DomainError(
                "PLAN_SUPERSEDED",
                f"digest {digest[:12]} belongs to an older plan version",
                f"The current plan is {plan.plan_id} with digest {plan.digest[:12]}; review it first.",
            )
        out = _Outcome()
        if decision == "approve":
            if Status(state["status"]) is not Status.AWAITING_APPROVAL:
                raise DomainError(
                    "INVALID_TRANSITION",
                    f"no approval is pending (incident is {state['status']})",
                    f"Incident stays {state['status']}.",
                )
            approval_id = f"APR-{self._new_id()[:8]}"
            out.events.append(
                self._event(
                    state,
                    "approval_granted",
                    actor,
                    {
                        "approval_id": approval_id,
                        "role": actor.role,
                        "plan_digest": digest,
                        "action_id": action_id,
                        "rationale": rationale,
                    },
                )
            )
            out.body = {"approval_id": approval_id, "plan_digest": digest, "status": state["status"]}
        elif decision == "reject":
            ((frm, to),) = self._transition(state, Status.NEEDS_REVIEW)
            out.events.append(
                self._event(
                    state, "approval_rejected", actor, {"plan_digest": digest, "rationale": rationale}, frm=frm, to=to
                )
            )
            out.body = {"status": to}
        else:
            ((frm, to),) = self._transition(state, Status.ESCALATED)
            out.events.append(
                self._event(
                    state,
                    "incident_escalated",
                    actor,
                    {"reason": rationale or "escalated by the approver"},
                    frm=frm,
                    to=to,
                )
            )
            out.body = {"status": to}
        return out

    def expire_if_due(self, incident_id: str) -> bool:
        """Escalate an unanswered approval request after the timeout. Never auto-approves."""
        incident = self.store.incident(incident_id)
        if not incident or incident.get("status") != Status.AWAITING_APPROVAL:
            return False
        doc = incident.get("doc") or {}
        req = doc.get("approval_request")
        if not req or self.decision_now(doc) < facts.require_time(req["expires_at"], "expires_at"):
            return False
        try:
            self.dispatch({"type": "expire_approval", "incident_id": incident_id}, Actor("system", "system"))
        except DomainError:
            return False
        return True

    def _expire_approval(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        req = state.get("approval_request")
        if Status(state["status"]) is not Status.AWAITING_APPROVAL or not req:
            raise DomainError("INVALID_TRANSITION", "no approval request is pending")
        now = self.decision_now(state)
        if now < facts.require_time(req["expires_at"], "expires_at"):
            raise DomainError("INVALID_TRANSITION", "the approval request has not expired yet")
        ((frm, to),) = self._transition(state, Status.ESCALATED)
        out = _Outcome()
        out.events.append(
            self._event(
                state, "approval_expired", actor, {"plan_digest": req["plan_digest"], "expired_at": req["expires_at"]}
            )
        )
        out.events.append(
            self._event(
                state,
                "incident_escalated",
                actor,
                {
                    "reason": f"approval by {req['approver_role']} not given within "
                    f"{self.policy.approval_timeout_minutes} min"
                },
                frm=frm,
                to=to,
            )
        )
        out.body = {"status": to}
        return out

    # ---- execution (R5) ----------------------------------------------------------------------------------------

    def _execute(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        plan_id = _need(cmd, "plan_id")
        action_id = _need(cmd, "action_id")
        key = _need(cmd, "idempotency_key")
        if plan_id not in {p["plan_id"] for p in state["plans"]}:
            raise DomainError("NOT_FOUND", f"plan {plan_id!r} not found")
        plan = self._plan(state)
        assert plan is not None
        old = plan.plan_id != plan_id
        if not old and plan.action(action_id) is None:
            raise DomainError("NOT_FOUND", f"action {action_id!r} not found in {plan_id}")
        # step 4: authorisation and approval
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "execute")
        if old:
            raise DomainError(
                "PLAN_SUPERSEDED",
                f"plan {plan_id} was replaced by {plan.plan_id}",
                f"Approve and execute the current plan (digest {plan.digest[:12]}).",
            )
        action = plan.action(action_id)
        assert action is not None
        if actor.role == "agent" and not (
            state["agent_enabled"] and action.required_autonomy == "L3" and state["autonomy"] == "L3"
        ):
            raise DomainError(
                "FORBIDDEN_ROLE",
                "the agent may execute only L3 allowlisted actions at autonomy L3",
                "Capability 'execute' for this action is held by: platform, sre.",
            )
        results = guards.evaluate(self._guard_context(tx, state, plan, action_id))
        combined = guards.combine(results)
        by = {r.guard: r for r in results}
        rec = by["human_recency"]
        appr = by["approval"]
        if combined == guards.AWAITING_APPROVAL:
            requested = (state.get("approval_request") or {}).get("plan_digest") == plan.digest
            stale = bool(appr.detail.get("stale_approvals"))
            if not stale and (requested or rec.outcome != guards.NEEDS_APPROVAL):
                raise DomainError(
                    "APPROVAL_MISSING",
                    f"action {action_id} needs a {appr.approver_role} approval",
                    f"Incident stays {state['status']}. Required by: "
                    f"{'; '.join(appr.detail.get('reasons', []))}. Approve plan digest "
                    f"{plan.digest[:12]} as role {appr.approver_role}.",
                )
        # step 5: state preconditions
        if Status(state["status"]) not in (Status.PLANNING, Status.AWAITING_APPROVAL):
            raise DomainError(
                "INVALID_TRANSITION",
                f"cannot execute while {state['status']}",
                f"Incident stays {state['status']}. Allowed next states: "
                f"{', '.join(sorted(lifecycle.TRANSITIONS[Status(state['status'])]))}.",
            )
        if combined == guards.AWAITING_APPROVAL:
            d = rec.detail
            raise DomainError(
                "RECENT_HUMAN_CHANGE",
                f"{d.get('principal') or 'an unknown principal'} changed the target "
                f"{d.get('age', '?')} before the decision time",
                f"Principal {d.get('principal')} committed {d.get('commit')} at {d.get('committed_at')} "
                f"(merged {d.get('merged_at')}, synced {d.get('synced_at')}); age {d.get('age')}. "
                f"Incident stays {state['status']}. A {appr.approver_role}-role approval of plan "
                f"digest {plan.digest[:12]} given after this change can authorise the action.",
            )
        if combined == guards.REFUSED:
            refused = [r for r in results if r.outcome == guards.REFUSE]
            sh = by["self_heal_ownership"]
            if sh.outcome == guards.REFUSE:
                raise DomainError(
                    "CONTROLLER_CONFLICT",
                    sh.reason,
                    f"Controller {sh.detail.get('controller')} owns {sh.detail.get('path')}. "
                    f"Plan rung '{sh.offer}' instead. Incident stays {state['status']}.",
                )
            raise DomainError(
                "POLICY_REFUSED",
                "; ".join(r.reason for r in refused),
                f"Refused by: {', '.join(r.guard for r in refused)}. No approval can override this.",
            )
        if combined == guards.HELD:
            held = [r for r in results if r.outcome == guards.HOLD_UNTIL]
            raise DomainError(
                "HOLD_ACTIVE",
                "; ".join(r.reason for r in held),
                f"Re-check after {held[0].until.isoformat() if held[0].until else 'the hold clears'}.",
            )
        bucket = self.clock.now().replace(minute=0, second=0, microsecond=0)
        if not tx.take_quota(bucket, self.policy.max_actions_per_hour):
            raise DomainError(
                "POLICY_REFUSED",
                f"the hourly action quota ({self.policy.max_actions_per_hour}) is spent",
                f"Next quota window starts {(bucket + timedelta(hours=1)).isoformat()}.",
            )
        ((frm, to),) = self._transition(state, Status.EXECUTING)
        accepted = self._event(
            state,
            "action_accepted",
            actor,
            {
                "action_id": action_id,
                "plan_id": plan.plan_id,
                "plan_digest": plan.digest,
                "action_digest": action.digest,
                "idempotency_key": key,
                "approval_id": appr.detail.get("approval_id"),
                "guard_results": [r.to_dict() for r in results],
            },
            frm=frm,
            to=to,
        )
        out = _Outcome(status_code=202, key_status="accepted")
        out.events.append(accepted)
        out.outbox.append(
            {
                "event_id": accepted["event_id"],
                "kind": "execute_action",
                "payload": {
                    "incident_id": state["incident_id"],
                    "plan_id": plan.plan_id,
                    "plan_digest": plan.digest,
                    "action_id": action_id,
                    "action_digest": action.digest,
                    "idempotency_key": key,
                    "approval_id": appr.detail.get("approval_id"),
                },
            }
        )
        out.body = {"action_id": action_id, "status": "queued", "idempotency_key": key, "incident_status": to}
        return out

    def _record_execution(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        action_id = _need(cmd, "action_id")
        outcome = _need(cmd, "outcome")
        if outcome not in ("applied", "failed", "uncertain", "refused", "escalated"):
            raise _bad("outcome must be applied, failed, uncertain, refused or escalated")
        ex = state["executions"].get(action_id)
        if ex is None:
            raise DomainError("NOT_FOUND", f"no accepted execution for action {action_id!r}")
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "record_execution")
        if ex["status"] != "queued":
            raise DomainError(
                "INVALID_TRANSITION",
                f"execution of {action_id} is already {ex['status']}",
                "A receipt is recorded once; inspect, never re-apply.",
            )
        out = _Outcome()
        receipt = _opt(cmd, "receipt", dict)
        if outcome == "applied":
            ((frm, to),) = self._transition(state, Status.VERIFYING)
            executed = self._event(
                state,
                "action_executed",
                actor,
                {
                    "action_id": action_id,
                    "outcome": outcome,
                    "receipt": receipt,
                    "note": "effect applied; recovery is not claimed until verified",
                },
                frm=frm,
                to=to,
            )
            out.events.append(executed)
            # Verification runs in the worker on post-action data only (R12); queue it with the receipt.
            out.outbox.append(
                {
                    "event_id": executed["event_id"],
                    "kind": "verify_action",
                    "payload": {"incident_id": state["incident_id"], "action_id": action_id},
                }
            )
        else:
            ((frm, to),) = self._transition(state, Status.ESCALATED)
            out.events.append(
                self._event(
                    state, "action_executed", actor, {"action_id": action_id, "outcome": outcome, "receipt": receipt}
                )
            )
            out.events.append(
                self._event(
                    state,
                    "incident_escalated",
                    actor,
                    {"reason": cmd.get("reason") or f"action {action_id} {outcome}"},
                    frm=frm,
                    to=to,
                )
            )
        scope = f"incident:{state['incident_id']}:execute"
        tx.settle_key(
            scope,
            ex["idempotency_key"],
            outcome,
            {"action_id": action_id, "status": "queued", "idempotency_key": ex["idempotency_key"], "outcome": outcome},
        )
        out.body = {"status": to}
        return out

    # ---- verification and closure (R6) ------------------------------------------------------------------------

    def _record_verification(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        facts_in = {k: cmd.get(k) for k in ("cause_removed", "symptom_resolved", "hold")}
        for k, v in facts_in.items():
            if v is not None and not isinstance(v, bool):
                raise _bad(f"{k} must be true, false or null (unknown)")
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "record_verification")
        if Status(state["status"]) is not Status.VERIFYING:
            raise DomainError("INVALID_TRANSITION", f"cannot verify while {state['status']}")
        route = _opt(cmd, "route")
        if route is not None and route not in ("replan", "replan_load_shed", "escalate"):
            raise _bad("route must be replan, replan_load_shed or escalate")
        record = {
            "verification_id": f"VER-{self._new_id()[:8]}",
            **facts_in,
            "route": route,
            "route_reason": _opt(cmd, "route_reason"),
            "evidence": cmd.get("evidence") or [],
            "provenance": cmd.get("provenance") or "unknown",
            "budget": cmd.get("budget"),
            "at": self.decision_now(state).isoformat(),
        }
        out = _Outcome(body={"verification_id": record["verification_id"]})
        values = list(facts_in.values())
        if all(v is True for v in values):
            out.events.append(self._event(state, "recovery_verified", actor, {"verification": record}))
            out.body["status"] = state["status"]
        elif any(v is False for v in values):
            if route == "escalate":
                ((frm, to),) = self._transition(state, Status.ESCALATED)
                reason = f"recovery not verified: {record['route_reason'] or 'escalation required'}"
            elif state["replans"] < self.policy.max_replans:
                ((frm, to),) = self._transition(state, Status.PLANNING)
                reason = "recovery not verified; back to planning within the retry budget"
            else:
                ((frm, to),) = self._transition(state, Status.ESCALATED)
                reason = f"recovery not verified after {state['replans']} replans; escalating"
            out.events.append(
                self._event(
                    state, "verification_failed", actor, {"verification": record, "reason": reason}, frm=frm, to=to
                )
            )
            if to == Status.ESCALATED:
                out.events.append(self._event(state, "incident_escalated", actor, {"reason": reason}))
            out.body["status"] = to
        else:
            out.events.append(
                self._event(
                    state,
                    "verification_pending",
                    actor,
                    {"verification": record, "reason": "post-action facts still unknown"},
                )
            )
            out.body["status"] = state["status"]
        return out

    # ---- worker side (stream 3B): re-check, saga steps and PR review -----------------------------------------------

    def state(self, incident_id: str) -> dict[str, Any]:
        events = self.store.events(stream_of(incident_id))
        if not events:
            raise DomainError("NOT_FOUND", f"incident {incident_id!r} not found")
        return fold(incident_id, events)

    def guard_preview(self, incident_id: str) -> dict[str, Any]:
        """Read-only "what if the AI's top cause were confirmed": the plan the ladder would propose for it and the real
        guard chain on that plan. Nothing is recorded; a confirmed plan's own evaluation always supersedes this."""
        state = self.state(incident_id)
        if state.get("plan"):
            return {"preview": False, "reason": "a plan exists: see its recorded guard results"}
        props = state["attribution"]["proposals"]
        # the latest proposal's first candidate is the AI's top cause (the order the Next step panel lists them)
        chosen = state["attribution"]["confirmed"] or (
            props[-1]["candidates"][0] if props and props[-1]["candidates"] else None
        )
        if chosen is None:
            return {"preview": False, "reason": "no proposed cause yet: the agent declined or is still attributing"}
        st = {**state, "attribution": {**state["attribution"], "confirmed": chosen}}
        cand = facts.Candidate.from_mapping(chosen)
        plan = ladder.propose(incident_id, f"{incident_id}:preview", 0, cand, self.policy, "preview", None)
        with self.store.transaction() as tx:
            results, combined = self._evaluate(tx, st, plan)
        return {
            "preview": True,
            "candidate": chosen,
            "plan": plan.to_dict(),
            "guard_results": results,
            "combined": combined,
        }

    def recheck(self, incident_id: str, action_id: str) -> dict[str, Any]:
        """Re-run the full guard chain immediately before the effect (worker, plan.md §5.2). Read-only.
        The execution being performed is excluded from the idempotency guard's executed set; any other run of the
        same action digest still refuses."""
        state = self.state(incident_id)
        ex = state["executions"].get(action_id)
        plan = self._plan(state)
        if ex is None:
            return {"ok": False, "code": "NOT_FOUND", "reason": f"no accepted execution for {action_id}"}
        if plan is None or plan.plan_id != ex["plan_id"] or plan.action(action_id) is None:
            return {
                "ok": False,
                "code": "PLAN_SUPERSEDED",
                "reason": f"plan {ex['plan_id']} is no longer current",
                "status": state["status"],
            }
        with self.store.transaction() as tx:
            ctx = self._guard_context(tx, state, plan, action_id)
        ctx = dataclasses.replace(
            ctx, executed_digests={d: k for d, k in ctx.executed_digests.items() if k != ex["idempotency_key"]}
        )
        results = guards.evaluate(ctx)
        combined = guards.combine(results)
        blocking = [r.to_dict() for r in results if r.outcome != guards.PASS]
        code = {
            guards.REFUSED: "POLICY_REFUSED",
            guards.HELD: "HOLD_ACTIVE",
            guards.AWAITING_APPROVAL: "APPROVAL_MISSING",
        }.get(combined)
        action = plan.action(action_id)
        assert action is not None
        return {
            "ok": combined == guards.ALLOWED,
            "combined": combined,
            "code": code,
            "blocking": blocking,
            "reason": "; ".join(r["reason"] for r in blocking) or "all guards pass",
            "action": plan.to_dict()["actions"][plan.actions.index(action)],
            "plan_digest": plan.digest,
            "status": state["status"],
            "execution": ex,
        }

    def _record_saga_step(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        action_id = _need(cmd, "action_id")
        step = _need(cmd, "step")
        status = _need(cmd, "status")
        if status not in ("ok", "failed", "held", "skipped"):
            raise _bad("status must be ok, failed, held or skipped")
        if action_id not in state["executions"]:
            raise DomainError("NOT_FOUND", f"no accepted execution for action {action_id!r}")
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "record_saga_step")
        if Status(state["status"]) is Status.RESOLVED:
            raise DomainError("INVALID_TRANSITION", "the incident is resolved; the saga is closed")
        kind = "saga_compensated" if cmd.get("compensation") else "saga_step"
        payload = {
            "action_id": action_id,
            "step": step,
            "status": status,
            "receipt": _opt(cmd, "receipt", dict),
            "pr": _opt(cmd, "pr", dict),
            "saga_status": _opt(cmd, "saga_status"),
            "labels": {"pr_record": "simulated", "ci": "simulated", "controller": "simulated"},
        }
        out = _Outcome(body={"step": step, "status": status})
        out.events.append(self._event(state, kind, actor, payload))
        return out

    def _review_pr(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        action_id = _need(cmd, "action_id")
        digest = _need(cmd, "diff_digest")
        decision = _opt(cmd, "decision") or "approve"
        if decision not in ("approve", "reject"):
            raise _bad("decision must be approve or reject")
        saga = state["sagas"].get(action_id)
        if saga is None or not saga.get("pr"):
            raise DomainError("NOT_FOUND", f"no open remediation PR for action {action_id!r}")
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "review_pr")
        if saga.get("review"):
            raise DomainError(
                "INVALID_TRANSITION",
                f"the PR for {action_id} was already {saga['review']['decision']}d",
                "A PR review is recorded once.",
            )
        if saga["status"] != "awaiting_review":
            raise DomainError("INVALID_TRANSITION", f"the PR saga is {saga['status']}, not awaiting review")
        if digest != saga["pr"].get("diff_digest"):
            raise DomainError(
                "PLAN_SUPERSEDED",
                "the PR diff changed since it was shown for review",
                f"Review diff digest {str(saga['pr'].get('diff_digest'))[:12]}.",
            )
        rationale = _need(cmd, "rationale")
        reviewed = self._event(
            state,
            "pr_reviewed",
            actor,
            {
                "action_id": action_id,
                "decision": decision,
                "diff_digest": digest,
                "rationale": rationale,
                "pr_id": saga["pr"].get("pr_id"),
            },
        )
        out = _Outcome(body={"action_id": action_id, "decision": decision})
        out.events.append(reviewed)
        out.outbox.append(
            {
                "event_id": reviewed["event_id"],
                "kind": "saga_step",
                "payload": {
                    "incident_id": state["incident_id"],
                    "action_id": action_id,
                    "op": "resume" if decision == "approve" else "abort",
                },
            }
        )
        return out

    def _return_to_planning(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        reason = _need(cmd, "reason")
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "return_to_planning")
        ((frm, to),) = self._transition(state, Status.PLANNING)
        out = _Outcome(body={"status": to})
        out.events.append(
            self._event(state, "verification_failed", actor, {"reason": reason, "human": True}, frm=frm, to=to)
        )
        return out

    def _close(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        rationale = _need(cmd, "rationale")
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "close")
        if not state["verification"]:
            raise DomainError(
                "VERIFICATION_REQUIRED",
                "closure needs a current verified recovery",
                f"Incident stays {state['status']}. Record a verification with cause removed, symptom "
                "resolved and hold met first.",
            )
        ((frm, to),) = self._transition(state, Status.RESOLVED, has_verification=True, has_closure=True)
        ver = state["verification"]
        closure = {
            "actor": actor.id,
            "role": actor.role,
            "rationale": rationale,
            "verification_id": ver["verification_id"],
            "verification_provenance": ver.get("provenance"),
            "budget": ver.get("budget") or state.get("budget"),
            "at": self.decision_now(state).isoformat(),
        }
        out = _Outcome(body={"status": to, "closure": closure})
        out.events.append(
            self._event(state, "incident_resolved", actor, {"closure": closure, "rationale": rationale}, frm=frm, to=to)
        )
        return out

    def _reopen(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        reason = _need(cmd, "reason")
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "reopen")
        ((frm, to),) = self._transition(state, Status.ATTRIBUTING)
        out = _Outcome(body={"status": to})
        out.events.append(
            self._event(
                state,
                "incident_reopened",
                actor,
                {"rationale": reason, "previous_closure": state["closure"]},
                frm=frm,
                to=to,
            )
        )
        return out

    def _escalate(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        reason = _need(cmd, "reason")
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "escalate")
        ((frm, to),) = self._transition(state, Status.ESCALATED)
        out = _Outcome(body={"status": to})
        out.events.append(self._event(state, "incident_escalated", actor, {"reason": reason}, frm=frm, to=to))
        return out

    def _resume(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        reason = _need(cmd, "reason")
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "resume")
        ((frm, to),) = self._transition(state, Status.PLANNING)
        out = _Outcome(body={"status": to})
        out.events.append(
            self._event(
                state,
                "incident_resumed",
                actor,
                {"rationale": reason, "escalation": state["escalation"]},
                frm=frm,
                to=to,
            )
        )
        return out

    # ---- operator controls ------------------------------------------------------------------------------------

    def _change_severity(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        severity = _need(cmd, "severity")
        reason = _need(cmd, "reason")
        if severity not in SEVERITIES:
            raise _bad(f"severity must be one of {SEVERITIES}")
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "change_severity")
        out = _Outcome(body={"severity": severity})
        out.events.append(
            self._event(
                state, "severity_changed", actor, {"before": state["severity"], "after": severity, "rationale": reason}
            )
        )
        return out

    def _set_autonomy(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        level = _need(cmd, "level")
        try:
            level_rank(level)
        except ValueError as exc:
            raise _bad(str(exc)) from exc
        gate()  # step 3: idempotency, after identifier resolution
        if actor.role == "agent":
            raise DomainError(
                "FORBIDDEN_ROLE",
                "the agent can never change its own autonomy",
                f"Capability 'set_autonomy' is held by: {cap.holders('set_autonomy')}.",
            )
        cap.require(actor, "set_autonomy")
        if level_rank(level) > level_rank(self.policy.max_operator_autonomy):
            raise DomainError("POLICY_REFUSED", f"{level} is above the policy cap {self.policy.max_operator_autonomy}")
        out = _Outcome(body={"autonomy": level})
        out.events.append(
            self._event(
                state,
                "autonomy_changed",
                actor,
                {"before": state["autonomy"], "after": level, "rationale": cmd.get("reason")},
            )
        )
        return out

    def _takeover(
        self, tx: Transaction, state: dict[str, Any], cmd: Mapping[str, Any], actor: Actor, gate: _Gate
    ) -> _Outcome:
        gate()  # step 3: idempotency, after identifier resolution
        cap.require(actor, "takeover")
        out = _Outcome(body={"agent_enabled": False})
        out.events.append(self._event(state, "takeover", actor, {"rationale": cmd.get("reason")}))
        return out

    def _control(self, cmd: Mapping[str, Any], actor: Actor, what: str) -> Result:
        if what == "kill_switch":
            on = _need(cmd, "on", bool)
            rationale = _need(cmd, "rationale")
            cap.require(actor, "kill_switch")
            key, value, ev_type = (
                "kill_switch",
                {"on": on, "by": actor.id, "rationale": rationale},
                "kill_switch_changed",
            )
        else:
            flag = _need(cmd, "flag")
            if flag not in CONTROL_FLAGS:
                raise _bad(f"flag must be one of {CONTROL_FLAGS}")
            if "value" not in cmd:
                raise _bad("field 'value' is required")
            if flag == "shadow_mode" and not isinstance(cmd["value"], bool):
                raise _bad("shadow_mode takes true or false")
            cap.require(actor, "control_flags")
            key, value, ev_type = flag, {"value": cmd["value"], "by": actor.id}, "control_flag_changed"
        for _attempt in range(3):
            try:
                with self.store.transaction() as tx:
                    row = tx.read_control(key)
                    version = tx.write_control(
                        key, {**value, "at": self.clock.now().isoformat()}, row["version"] if row else 0
                    )
                    ev = self._event(
                        None, ev_type, actor, {"key": key, "before": row["value"] if row else None, "after": value}
                    )
                    tx.append(CONTROL_STREAM, tx.version(CONTROL_STREAM), [ev])
                self._publish([ev])
                return Result(200, {"key": key, "value": value, "version": version})
            except ConcurrencyConflict:
                continue
        raise DomainError("INVALID_TRANSITION", "control changed concurrently; retry")
