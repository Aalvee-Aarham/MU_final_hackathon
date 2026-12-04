"""Worker execution (R5 execution half, R6, R12, R17; plan.md §5.2, §8.8).

The worker claims outbox rows with a lease (the claim commits on its own, so the external effect runs outside any
database transaction) and handles each kind:

- execute_action: kill switch -> inspect by idempotency key (never blind-repeat) -> full guard re-check -> current
  value precondition -> apply -> receipt. A crash after the effect and before the receipt is finalised from the
  inspected receipt; an ambiguous inspection escalates instead of re-applying.
- saga_step: the Git-native PR saga (application/saga.py).
- verify_action: three facts on post-action windows only; verified / failed (replan, load shed or escalate) / pending.
- run_pipeline: the stage runner shell (application/stages.py).

Every state change goes through IncidentCommand.dispatch as the `system` role; nothing here writes incident events.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from ops.domain import verification as ver
from ops.domain.capabilities import Actor
from ops.domain.errors import DomainError
from ops.domain.ladder import POD_SERVING
from ops.domain.plan import plan_from_dict
from ops.domain.ports import Clock, Plant, Remediation, Telemetry, TransactionalStore

from .alerts import AlertService
from .commands import CommandService

log = logging.getLogger("ops.worker")
WORKER = Actor("worker", "system")
TRANSIENT_CODES = ("DEGRADED_DEPENDENCY",)


class _NoTelemetry:
    def span(self, name: str, attributes: Mapping[str, Any]):
        return nullcontext()

    def count(self, name: str, value: int, attributes: Mapping[str, Any]) -> None:
        return None


@dataclass
class Outcome:
    status: str  # done | pending | dead
    receipt: dict[str, Any] = field(default_factory=dict)
    available_at: datetime | None = None


@dataclass
class WorkerConfig:
    owner: str = "worker-1"
    lease_seconds: int = 30
    max_attempts: int = 5
    retry_base_seconds: int = 2
    verify_recheck_seconds: int = 30
    verify_extra_minutes: int = 10  # simulated minutes beyond the required hold before reporting "pending"
    min_requests: int = 100
    objective: Callable[[str | None], float] = lambda service: 0.999


class Executor:
    def __init__(
        self,
        store: TransactionalStore,
        commands: CommandService,
        clock: Clock,
        plant: Any,  # SimulatedPlant: Remediation (out_of_band) + Plant + prepare()
        alerts: AlertService,
        saga: Any = None,  # application.saga.Saga, for the git channel
        telemetry: Telemetry | None = None,
        config: WorkerConfig | None = None,
        stages: Any = None,
    ) -> None:
        self.store, self.commands, self.clock = store, commands, clock
        self.plant: Plant = plant
        self.remediation: Remediation = plant
        self.alerts, self.saga, self.stages = alerts, saga, stages
        self.telemetry: Telemetry = telemetry or _NoTelemetry()
        self.cfg = config or WorkerConfig()

    # ---- loop ---------------------------------------------------------------------------------------------------

    def beat(self) -> None:
        with self.store.transaction() as tx:
            tx.beat("worker", self.cfg.owner, self.clock.now())

    def run_once(self) -> dict[str, Any] | None:
        """Claim and handle one row. Returns a summary, or None when nothing is ready."""
        now = self.clock.now()
        with self.store.transaction() as tx:
            row = tx.claim_outbox(self.cfg.owner, now, self.cfg.lease_seconds)
        if row is None:
            return None
        attrs = {
            "outbox.kind": row["kind"],
            "outbox.id": row["id"],
            "incident.id": row["payload"].get("incident_id") or "",
            "instance.id": self.cfg.owner,
        }
        with self.telemetry.span(f"worker.{row['kind']}", attrs):
            try:
                out = self.handle(row)
            except DomainError as exc:
                out = self._failed(row, exc.code, exc.message, transient=exc.code in TRANSIENT_CODES)
            except Exception as exc:  # an adapter bug must not kill the loop; the row is retried, then dead-lettered
                log.exception("outbox row %s failed", row["id"])
                out = self._failed(row, "INTERNAL", type(exc).__name__, transient=True)
        with self.store.transaction() as tx:
            kept = tx.finish_outbox(row["id"], self.cfg.owner, out.status, out.receipt, out.available_at)
        self.telemetry.count("worker.rows", 1, {"kind": row["kind"], "status": out.status})
        return {"id": row["id"], "kind": row["kind"], "status": out.status, "lease_kept": kept, **out.receipt}

    def drain(self, limit: int = 1000) -> list[dict[str, Any]]:
        done = []
        for _ in range(limit):
            r = self.run_once()
            if r is None:
                break
            done.append(r)
        return done

    def _failed(self, row: Mapping[str, Any], code: str, message: str, *, transient: bool) -> Outcome:
        if transient and row["attempts"] < self.cfg.max_attempts:
            delay = self.cfg.retry_base_seconds * 2 ** (row["attempts"] - 1)
            return Outcome(
                "pending",
                {"error": code, "message": message, "retry_in_s": delay},
                self.clock.now() + timedelta(seconds=delay),
            )
        iid = row["payload"].get("incident_id")
        if row["kind"] == "execute_action" and iid:
            self._record(
                iid,
                row["payload"]["action_id"],
                "uncertain",
                {"error": code, "message": message, "attempts": row["attempts"]},
                reason=f"worker could not establish the effect state ({code}); not re-applied",
            )
        return Outcome("dead", {"error": code, "message": message})

    def handle(self, row: Mapping[str, Any]) -> Outcome:
        kind, payload = row["kind"], row["payload"]
        if kind == "execute_action":
            return self.execute(payload, row)
        if kind == "verify_action":
            return self.verify(payload)
        if kind == "saga_step":
            if self.saga is None:
                raise DomainError("DEGRADED_DEPENDENCY", "the Git saga is not configured in this worker")
            return self.saga.step(payload, row)
        if kind == "run_pipeline":
            if self.stages is None:
                return Outcome("done", {"skipped": "no stage runner configured"})
            return Outcome("done", self.stages.run(payload))
        return Outcome("dead", {"error": "UNKNOWN_KIND", "message": f"no handler for outbox kind {kind!r}"})

    # ---- execute_action -----------------------------------------------------------------------------------------

    def _record(
        self, iid: str, action_id: str, outcome: str, receipt: Mapping[str, Any], reason: str | None = None
    ) -> str:
        """RecordReceipt. A receipt that was already recorded (a crash after recording, before finishing the row)
        is not an error: the effect and its audit row both exist."""
        cmd = {
            "type": "record_execution",
            "incident_id": iid,
            "action_id": action_id,
            "outcome": outcome,
            "receipt": dict(receipt),
        }
        if reason:
            cmd["reason"] = reason
        try:
            return self.commands.dispatch(cmd, WORKER).body["status"]
        except DomainError as exc:
            if exc.code == "INVALID_TRANSITION" and "already" in exc.message:
                return "already_recorded"
            raise

    def plant_context(self, state: Mapping[str, Any], desired_values: Mapping[str, Any] | None = None) -> dict:
        cand = state["attribution"]["confirmed"] or {}
        changes = [c for c in cand.get("changes", []) if c.get("field")]
        current = {c["field"]: c.get("current") for c in changes}
        previous = {c["field"]: c.get("previous") for c in changes}
        if (cand.get("target") or {}).get("kind") == "Pod":  # a pod named as the cause is serving until quarantined
            current.setdefault(POD_SERVING, "true")
            previous.setdefault(POD_SERVING, "true")
        for obs in state.get("observed_changes") or []:  # later changes to the same object are part of live state
            if obs.get("field") and (obs.get("target") or {}).get("path") == (cand.get("target") or {}).get("path"):
                current[obs["field"]] = obs.get("current")
        ctx = state.get("context") or {}
        target = cand.get("target") or {}
        loc = "/".join(x for x in (target.get("repository"), target.get("path")) if x)
        owned = any(
            loc == str(c.get("path", "")).strip("/") or loc.startswith(str(c.get("path", "")).strip("/") + "/")
            for c in ctx.get("controllers") or []
        )
        desired = dict(desired_values) if desired_values is not None else (dict(current) if owned else None)
        stats = self.store.run_stats(state["run_id"]) if state.get("run_id") else None
        if stats is None:  # Part II has no request rows: use the edge population the observe stage measured, if any
            stats = self._observed_population(state["incident_id"])
        # set by the pipeline (absent on a hand-entered correction): the config in force while the data was observed
        observed = cand.get("config_at_decision") or {}
        reverted = any(k in current and current[k] != v for k, v in observed.items())
        return {
            "incident_id": state["incident_id"],
            "start": state["decision_time"],
            **({"observed_config": {**current, **observed}} if reverted else {}),
            "target": target,
            "current": current,
            "previous": previous,
            "desired": desired,
            "stats": stats,
            "controllers": ctx.get("controllers") or [],
            "sync_windows": ctx.get("sync_windows") or [],
        }

    def _observed_population(self, iid: str) -> dict[str, Any] | None:
        for e in self.store.events(f"incident:{iid}"):
            if e["type"] == "evidence_collected":
                pop = (((e.get("payload") or {}).get("observe") or {}).get("summary") or {}).get("edge_population")
                return dict(pop) if pop else None
        return None

    def execute(self, payload: Mapping[str, Any], row: Mapping[str, Any]) -> Outcome:
        iid, action_id, key = payload["incident_id"], payload["action_id"], payload["idempotency_key"]
        state = self.commands.state(iid)
        ex = state["executions"].get(action_id)
        if ex is None or ex["status"] != "queued":
            return Outcome("done", {"note": "execution already settled", "execution": ex and ex["status"]})
        check = self.commands.recheck(iid, action_id)
        channel = (check.get("action") or {}).get("channel")
        if channel == "git":
            if self.saga is None:
                raise DomainError("DEGRADED_DEPENDENCY", "the Git saga is not configured in this worker")
            return self.saga.start(payload, row, state, check)
        if self._kill_switch():
            self._record(
                iid,
                action_id,
                "refused",
                {"guard": "kill_switch"},
                reason="kill switch turned on before the effect; nothing was applied",
            )
            return Outcome("done", {"outcome": "refused", "why": "kill_switch"})
        with self.telemetry.span("remediation.inspect", {"incident.id": iid, "action.id": action_id}):
            prior = self.remediation.inspect(iid, key)
        if prior is not None:  # crash after the effect, before the receipt: finalise, never re-apply
            status = self._record(iid, action_id, "applied", {**prior, "finalized_by_inspection": True})
            return Outcome("done", {"outcome": "applied", "finalized": True, "incident_status": status})
        if not check["ok"]:
            self._record(
                iid,
                action_id,
                "refused",
                {"code": check.get("code"), "blocking": check.get("blocking")},
                reason=f"guard re-check before the effect: {check['reason']}",
            )
            return Outcome("done", {"outcome": "refused", "why": check.get("code")})
        action = check["action"]
        if (
            action["channel"] == "none"
        ):  # escalate rung: no target effect; the receipt and the escalation are one record
            self._record(
                iid,
                action_id,
                "escalated",
                {"provenance": "none (no target effect)", "rung": action["rung"]},
                reason="plan rung is escalate: a human takes over with the evidence bundle",
            )
            return Outcome("done", {"outcome": "escalated"})
        command = {"incident_id": iid, "action": action, "context": self.plant_context(state)}
        if action["changes"]:
            dry = self.remediation.dry_run(command)
            if not dry["matches"]:
                self._record(
                    iid,
                    action_id,
                    "refused",
                    {"stale_precondition": dry["stale"]},
                    reason="stale precondition: the live value changed since the plan; replan, never overwrite",
                )
                return Outcome("done", {"outcome": "refused", "why": "stale_precondition"})
        with self.telemetry.span(
            "remediation.apply", {"incident.id": iid, "action.id": action_id, "action.rung": action["rung"]}
        ):
            receipt = self.remediation.apply(command, key)
        status = self._record(iid, action_id, "applied", receipt)
        self.telemetry.count("actions", 1, {"result": "applied", "rung": action["rung"]})
        return Outcome("done", {"outcome": "applied", "incident_status": status})

    def _kill_switch(self) -> bool:
        with self.store.transaction() as tx:
            row = tx.read_control("kill_switch")
        return bool(((row or {}).get("value") or {}).get("on"))

    # ---- verify_action ------------------------------------------------------------------------------------------

    def _targets(self, state: Mapping[str, Any]) -> dict[str, Any]:
        """Field values our applied actions set, in execution order (a later action wins)."""
        plans = {
            e["payload"]["plan"]["plan_id"]: plan_from_dict(e["payload"]["plan"])
            for e in self.store.events(f"incident:{state['incident_id']}")
            if e["type"] in ("plan_proposed", "plan_edited")
        }
        targets: dict[str, Any] = {}
        for action_id, ex in state["executions"].items():
            if ex["status"] != "applied" or ex["plan_id"] not in plans:
                continue
            action = plans[ex["plan_id"]].action(action_id)
            if action is None:
                continue
            for c in action.changes:
                targets[c.path] = c.desired
            for path, value in ((ex.get("receipt") or {}).get("preserved_values") or {}).items():
                targets[path] = value  # a field a later change owns: verification expects the preserved value
        return targets

    def verify(self, payload: Mapping[str, Any]) -> Outcome:
        iid, action_id = payload["incident_id"], payload["action_id"]
        state = self.commands.state(iid)
        if state["status"] != "VERIFYING":
            return Outcome("done", {"note": f"incident is {state['status']}; nothing to verify"})
        if self.plant.snapshot(iid) is None:
            self.plant.prepare(self.plant_context(state))
        receipt = (state["executions"].get(action_id) or {}).get("receipt") or {}
        snap = self.plant.snapshot(iid) or {}
        applied_at = datetime.fromisoformat(receipt.get("applied_at") or snap["now"])
        targets = self._targets(state)
        required = ver.required_hold(snap.get("controllers") or [])
        objective = self.cfg.objective(state.get("service"))
        horizon = int(required.total_seconds() // 60) + self.cfg.verify_extra_minutes
        v, samples = None, []
        for _ in range(horizon):
            adv = self.plant.advance(iid, 1)
            self.alerts.on_plant_events(iid, adv["events"], applied_at)
            snap = self.plant.snapshot(iid) or snap
            v, samples = self._judge(snap, applied_at, targets, objective, required)
            if v.outcome == ver.VERIFIED:
                break
            if v.outcome == ver.FAILED and (v.regressed or self._failing_twice(samples)):
                break
        self.alerts.evaluate_burn(iid, snap.get("windows") or [], objective)
        if v is not None and v.cause_removed.value is True:
            self.alerts.controller_aligned(iid, "live state equals the action's target")
        if (
            v is None
            or v.outcome == ver.PENDING
            or (v.outcome == ver.FAILED and not (v.regressed or self._failing_twice(samples)))
        ):
            if not self._pending_recorded(iid, action_id):
                self._send(iid, action_id, v, samples, pending=True)  # once per action, not on every re-check
            if not samples and (snap.get("calibration") or {}).get("demand") is None:
                # The plant could not be calibrated from this incident's data, so it is deterministic that no
                # post-action window will ever appear: stop re-checking (the incident stays VERIFYING, recorded as
                # pending; a human returns it to planning or escalates). Re-checking forever only burns the worker.
                return Outcome(
                    "done",
                    {"verification": "pending", "stopped": "plant not identifiable from this incident's data"},
                )
            return Outcome(
                "pending",
                {"verification": "pending"},
                self.clock.now() + timedelta(seconds=self.cfg.verify_recheck_seconds),
            )
        result = self._send(iid, action_id, v, samples)
        return Outcome("done", {"verification": v.outcome, "incident_status": result})

    def _pending_recorded(self, iid: str, action_id: str) -> bool:
        for e in self.store.events(f"incident:{iid}"):
            if e["type"] != "verification_pending":
                continue
            evidence = ((e.get("payload") or {}).get("verification") or {}).get("evidence") or []
            if any(isinstance(x, Mapping) and x.get("action_id") == action_id for x in evidence):
                return True
        return False

    @staticmethod
    def _failing_twice(samples: list[ver.Sample]) -> bool:
        last = samples[-2:]
        return len(last) == 2 and all(s.cause is False or s.symptom is False for s in last)

    def _judge(
        self,
        snap: Mapping[str, Any],
        applied_at: datetime,
        targets: Mapping[str, Any],
        objective: float,
        required: timedelta,
    ) -> tuple[ver.Verdict, list[ver.Sample]]:
        windows = [w for w in snap.get("windows") or [] if datetime.fromisoformat(w["start"]) >= applied_at]
        samples, cause, symptom = [], ver.Finding(None, "no post-action window"), ver.Finding(None, "no data")
        typed = [
            ver.Window(
                datetime.fromisoformat(w["start"]),
                datetime.fromisoformat(w["end"]),
                w["total"],
                w["good"],
                w["provenance"],
                w.get("response_flags", "-"),
            )
            for w in windows
        ]
        for i, w in enumerate(windows):
            cause = ver.cause_removed(targets, w["live"], w.get("desired"), w.get("synced"))
            symptom = ver.symptom_resolved(typed[: i + 1], applied_at, objective, self.cfg.min_requests)
            samples.append(ver.Sample(datetime.fromisoformat(w["end"]), cause.value, symptom.value))
        held, regressed = ver.hold(samples, required)
        return ver.verdict(cause, symptom, held, regressed), samples

    def _send(
        self, iid: str, action_id: str, v: ver.Verdict | None, samples: list[ver.Sample], pending: bool = False
    ) -> str:
        snap = self.plant.snapshot(iid) or {}
        post = [w for w in snap.get("windows") or [] if samples and w["end"] >= samples[0].at.isoformat()]
        total = sum(w["total"] for w in post)
        bad = sum(w["total"] - w["good"] for w in post)
        cmd: dict[str, Any] = {
            "type": "record_verification",
            "incident_id": iid,
            "cause_removed": None if pending or v is None else v.cause_removed.value,
            "symptom_resolved": None if pending or v is None else v.symptom_resolved.value,
            "hold": None if pending or v is None else v.hold.value,
            "provenance": "simulated",
            "evidence": [
                {
                    "action_id": action_id,
                    "cause_removed": v and {"reason": v.cause_removed.reason, **v.cause_removed.evidence},
                    "symptom_resolved": v and {"reason": v.symptom_resolved.reason, **v.symptom_resolved.evidence},
                    "hold": v and {"reason": v.hold.reason, **v.hold.evidence},
                    "regressed": bool(v and v.regressed),
                    "post_windows": len(post),
                    "plant_model": snap.get("model"),
                    "label": "SIMULATED: plant model, not measured",
                }
            ],
            "budget": {"post_action_requests": total, "post_action_errors": bad, "provenance": "simulated"},
        }
        if v is not None and not pending and v.outcome == ver.FAILED:
            route, why = ver.failure_route(v)
            cmd.update(route=route, route_reason=why)
        if pending:
            cmd["evidence"][0]["note"] = "post-action facts still unknown after the simulated horizon"
        status = self.commands.dispatch(cmd, WORKER).body.get("status")
        self.telemetry.count("verifications", 1, {"outcome": "pending" if pending else (v.outcome if v else "none")})
        return status
