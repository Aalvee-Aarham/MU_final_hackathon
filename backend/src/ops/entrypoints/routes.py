"""Durable incident API (plan.md §7.1). Thin: it resolves the demo actor, maps HTTP to commands, and returns the
command result. Every decision is made by the command service and the domain.

Only the human demo roles (sre, platform, owner, manager) are accepted over HTTP. The agent and the pipeline/worker
act through IncidentCommand.dispatch inside the worker process, never through a browser-settable header.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ops.domain import capabilities as cap
from ops.domain.capabilities import HUMAN_ROLES, Actor
from ops.domain.errors import DomainError
from ops.entrypoints import bootstrap

router = APIRouter()


def actor_from(user: str | None, role: str | None, service: str | None) -> Actor:
    if not user or not role:
        raise DomainError("FORBIDDEN_ROLE", "no demo identity", "Send X-Demo-User and X-Demo-Role headers.")
    if role not in HUMAN_ROLES:
        raise DomainError(
            "FORBIDDEN_ROLE",
            f"role {role!r} cannot use the HTTP API",
            f"HTTP roles: {', '.join(HUMAN_ROLES)}. The agent acts only through the worker.",
        )
    return Actor(user, role, service)


def demo_actor(
    x_demo_user: str | None = Header(default=None),
    x_demo_role: str | None = Header(default=None),
    x_demo_service: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> Actor:
    """The caller's identity: a verified OIDC bearer token when AUTH_MODE=oidc (demo headers ignored), else the demo
    role selector's headers."""
    from ops.entrypoints import auth

    if auth.mode() == "oidc":
        return auth.actor_from_bearer(authorization)
    return actor_from(x_demo_user, x_demo_role, x_demo_service)


DemoActor = Annotated[Actor, Depends(demo_actor)]


def _reply(result: Any) -> JSONResponse:
    return JSONResponse(
        result.body,
        status_code=result.status_code,
        headers={"X-Idempotent-Replay": "true"} if result.replayed else None,
    )


def _dispatch(command: dict[str, Any], actor: Actor) -> JSONResponse:
    return _reply(bootstrap.get().commands.dispatch({k: v for k, v in command.items() if v is not None}, actor))


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AttributionBody(_Body):
    decision: Literal["confirm", "correct", "decline"]
    candidate_id: str | None = None
    candidate: dict[str, Any] | None = None
    rationale: str | None = None
    missing: list[str] | None = None
    idempotency_key: str | None = None


class SeverityBody(_Body):
    severity: Literal["SEV-1", "SEV-2", "SEV-3", "UNATTRIBUTED"]
    reason: str = Field(min_length=1)


class PlanBody(_Body):
    rung: str | None = None
    base_plan_id: str | None = None
    edits: list[dict[str, Any]] | None = None
    idempotency_key: str | None = None


class ApprovalBody(_Body):
    plan_digest: str = Field(min_length=8)
    decision: Literal["approve", "reject", "escalate"] = "approve"
    action_id: str | None = None
    rationale: str | None = None
    idempotency_key: str | None = None


class ActionBody(_Body):
    plan_id: str
    action_id: str
    idempotency_key: str | None = None


class PrReviewBody(_Body):
    diff_digest: str = Field(min_length=8)
    decision: Literal["approve", "reject"] = "approve"
    rationale: str = Field(min_length=1)
    idempotency_key: str | None = None


class VerificationBody(_Body):
    decision: Literal["return_to_planning"]
    reason: str = Field(min_length=1)


class RationaleBody(_Body):
    rationale: str = Field(min_length=1)
    idempotency_key: str | None = None


class ReasonBody(_Body):
    reason: str = Field(min_length=1)


class AutonomyBody(_Body):
    level: Literal["L0", "L1", "L2", "L3"]
    reason: str | None = None


class KillSwitchBody(_Body):
    on: bool
    rationale: str = Field(min_length=1)


class FlagBody(_Body):
    flag: Literal["agent_runaway", "llm_slow_ms", "shadow_mode"]
    value: bool | int


class RunBody(_Body):
    source: Literal["fixture", "live"] = "fixture"
    dataset: str = Field(min_length=1)
    reading: Literal["corrected", "legacy"] | None = None
    seed: int | None = None


# ---- reads --------------------------------------------------------------------------------------------------------


@router.get("/auth/me")
def whoami(actor: DemoActor) -> dict:
    from ops.entrypoints import auth

    return {"user": actor.id, "role": actor.role, "service": actor.service, "mode": auth.mode()}


@router.get("/incidents")
def list_incidents(
    actor: DemoActor,
    status: str | None = None,
    severity: str | None = None,
    service: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> dict:
    cap.require(actor, "read")
    return bootstrap.get().queries.incidents(
        {"status": status, "severity": severity, "service": service, "limit": limit, "offset": offset}
    )


@router.get("/incidents/{incident_id}")
def get_incident(incident_id: str, actor: DemoActor) -> dict:
    cap.require(actor, "read")
    return bootstrap.get().queries.incident(incident_id)


@router.get("/incidents/{incident_id}/guard-preview")
def guard_preview(incident_id: str, actor: DemoActor) -> dict:
    cap.require(actor, "read")
    return bootstrap.get().commands.guard_preview(incident_id)


@router.get("/incidents/{incident_id}/trajectory")
def trajectory(incident_id: str, actor: DemoActor) -> dict:
    cap.require(actor, "read")
    return bootstrap.get().queries.trajectory(incident_id)


@router.get("/history/{entity_id:path}")
def history(entity_id: str, actor: DemoActor) -> dict:
    cap.require(actor, "read")
    return bootstrap.get().queries.history(entity_id)


@router.get("/runs/{run_id}")
def get_run(run_id: str, actor: DemoActor) -> dict:
    cap.require(actor, "read")
    return bootstrap.get().queries.run(run_id)


@router.get("/control")
def get_control(actor: DemoActor) -> dict:
    cap.require(actor, "read")
    svc = bootstrap.get()
    with svc.store.transaction() as tx:
        rows = {k: tx.read_control(k) for k in ("kill_switch", "agent_runaway", "llm_slow_ms", "shadow_mode")}
    return {
        "control": rows,
        "policy": {
            "default_autonomy": svc.policy.default_autonomy,
            "max_operator_autonomy": svc.policy.max_operator_autonomy,
            "guards": list(svc.policy.guards),
        },
    }


# ---- commands -----------------------------------------------------------------------------------------------------


@router.post("/runs", status_code=202)
def start_run(body: RunBody, actor: DemoActor) -> JSONResponse:
    return JSONResponse(bootstrap.get().runs.start(body.model_dump(), actor), status_code=202)


@router.post("/incidents/{incident_id}/attribution")
def review_attribution(incident_id: str, body: AttributionBody, actor: DemoActor) -> JSONResponse:
    return _dispatch({"type": "review_attribution", "incident_id": incident_id, **body.model_dump()}, actor)


@router.patch("/incidents/{incident_id}")
def change_severity(incident_id: str, body: SeverityBody, actor: DemoActor) -> JSONResponse:
    return _dispatch({"type": "change_severity", "incident_id": incident_id, **body.model_dump()}, actor)


@router.post("/incidents/{incident_id}/plans")
def propose_plan(incident_id: str, body: PlanBody, actor: DemoActor) -> JSONResponse:
    return _dispatch({"type": "propose_plan", "incident_id": incident_id, **body.model_dump()}, actor)


@router.post("/incidents/{incident_id}/approvals")
def approve(incident_id: str, body: ApprovalBody, actor: DemoActor) -> JSONResponse:
    return _dispatch({"type": "approve", "incident_id": incident_id, **body.model_dump()}, actor)


@router.post("/incidents/{incident_id}/actions")
def execute(
    incident_id: str, body: ActionBody, actor: DemoActor, idempotency_key: str | None = Header(default=None)
) -> JSONResponse:
    if idempotency_key and body.idempotency_key and idempotency_key != body.idempotency_key:
        raise DomainError("VALIDATION_ERROR", "Idempotency-Key header and body idempotency_key differ")
    key = idempotency_key or body.idempotency_key
    if not key:
        raise DomainError(
            "VALIDATION_ERROR",
            "an idempotency key is required to execute an action",
            "Send the Idempotency-Key header (or idempotency_key in the body).",
        )
    return _dispatch(
        {
            "type": "execute",
            "incident_id": incident_id,
            "plan_id": body.plan_id,
            "action_id": body.action_id,
            "idempotency_key": key,
        },
        actor,
    )


@router.post("/incidents/{incident_id}/actions/{action_id}/pr-review")
def review_pr(incident_id: str, action_id: str, body: PrReviewBody, actor: DemoActor) -> JSONResponse:
    """Human review of the exact diff digest of a remediation PR (R11). Only the platform role holds it."""
    return _dispatch(
        {"type": "review_pr", "incident_id": incident_id, "action_id": action_id, **body.model_dump()}, actor
    )


@router.get("/platform/status")
def platform_status() -> dict:
    """Readable without an identity and when the store is down (R13, R17): it reports, it never decides."""
    from ops.entrypoints import api

    try:
        services = bootstrap.get()
    except DomainError as exc:
        return {
            "instance": api.INSTANCE_ID,
            "store": {"ready": False, "reason": exc.message},
            "read_only": True,
            "telemetry": api.TELEMETRY.status(),
            "own_slo": api.TELEMETRY.own_slo(),
            "degraded": ["shared store unavailable: actions fail closed, UI is read-only"],
        }
    return services.platform.status(api.INSTANCE_ID, api.TELEMETRY)


@router.post("/incidents/{incident_id}/verification")
def verification(incident_id: str, body: VerificationBody, actor: DemoActor) -> JSONResponse:
    return _dispatch({"type": "return_to_planning", "incident_id": incident_id, "reason": body.reason}, actor)


@router.post("/incidents/{incident_id}/closure")
def close(incident_id: str, body: RationaleBody, actor: DemoActor) -> JSONResponse:
    return _dispatch({"type": "close", "incident_id": incident_id, **body.model_dump()}, actor)


@router.post("/incidents/{incident_id}/autonomy")
def set_autonomy(incident_id: str, body: AutonomyBody, actor: DemoActor) -> JSONResponse:
    return _dispatch({"type": "set_autonomy", "incident_id": incident_id, **body.model_dump()}, actor)


@router.post("/incidents/{incident_id}/{verb}")
def lifecycle_verb(
    incident_id: str, verb: Literal["reopen", "escalate", "resume", "takeover"], body: ReasonBody, actor: DemoActor
) -> JSONResponse:
    return _dispatch({"type": verb, "incident_id": incident_id, "reason": body.reason}, actor)


@router.post("/control/kill-switch")
def kill_switch(body: KillSwitchBody, actor: DemoActor) -> JSONResponse:
    return _dispatch({"type": "set_kill_switch", **body.model_dump()}, actor)


@router.post("/control/flags")
def control_flag(body: FlagBody, actor: DemoActor) -> JSONResponse:
    return _dispatch({"type": "set_control_flag", **body.model_dump()}, actor)
