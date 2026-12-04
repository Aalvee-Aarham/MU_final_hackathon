"""Integrations. Thin, like routes.py: authenticate the caller, map the payload to a command, let the core decide. No
process-local truth: alert dedupe is a store append, chat approvals are ordinary `approve` commands.

- Alertmanager webhook (roadmap #1). Routing is labelled DEMO: live runs are not wired yet (RunService rejects
  source=live), so a firing alert replays the recorded dataset its labels route to in config/alerts.yaml. Only this
  entrypoint and that file know dataset names.
- Slack (roadmap #2). The interactions endpoint is the real Slack contract (form-encoded `payload`, v0 HMAC-SHA256
  over timestamp and body, 5-minute window); Slack users map to human identities in config/chat.yaml. The channel and
  the click endpoint are a labelled DEMO stand-in for Slack itself: Block Kit built from the event log, and a click
  that is signed and sent through the same verified handler."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.parse
from typing import Annotated, Any

from fastapi import APIRouter, Body, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, ValidationError
from starlette.concurrency import run_in_threadpool

from ops.adapters import config_yaml
from ops.domain import capabilities as cap
from ops.domain.capabilities import Actor
from ops.domain.errors import ConcurrencyConflict, DomainError
from ops.entrypoints import bootstrap
from ops.entrypoints.routes import DemoActor

router = APIRouter()
ALERTMANAGER = Actor("alertmanager", "system")
SLACK_WINDOW_S = 300
_DEMO_SECRET = secrets.token_hex(16)  # demo click only: signs and verifies inside one request, never leaves the process


class AmAlert(BaseModel):
    model_config = ConfigDict(extra="allow")
    status: str
    labels: dict[str, str]
    annotations: dict[str, str] = {}
    startsAt: str
    fingerprint: str | None = None


class AmPayload(BaseModel):
    model_config = ConfigDict(extra="allow")
    alerts: list[AmAlert]
    commonLabels: dict[str, str] = {}


def _bearer(authorization: str | None, env: str) -> None:
    expected = os.environ.get(env)
    if not expected:
        raise DomainError("DEGRADED_DEPENDENCY", "alert webhook disabled", f"Set {env} on the API to enable it.")
    given = (authorization or "").removeprefix("Bearer ").strip() if (authorization or "").startswith("Bearer ") else ""
    if not hmac.compare_digest(given.encode(), expected.encode()):
        raise DomainError("UNAUTHENTICATED", "missing or wrong bearer token", "Alertmanager: http_config.authorization")


def route(labels: dict[str, str]) -> str | None:
    """First route in config/alerts.yaml whose `match` labels all equal the alert's labels."""
    for r in config_yaml.load("alerts").get("routes") or []:
        if all(labels.get(k) == str(v) for k, v in (r.get("match") or {}).items()):
            return str(r["dataset"])
    return None


def _claimed_run(claim: str) -> str | None:
    events = bootstrap.get().store.events(claim)
    return events[0]["payload"].get("run_id") if events else None


@router.post("/integrations/alertmanager", status_code=202)
def alertmanager(
    body: Annotated[dict[str, Any], Body()], authorization: str | None = Header(default=None)
) -> JSONResponse:
    _bearer(authorization, "ALERT_WEBHOOK_TOKEN")
    try:
        payload = AmPayload.model_validate(body)
    except ValidationError as exc:
        raise DomainError("VALIDATION_ERROR", "not an Alertmanager webhook payload", str(exc)[:400]) from exc
    runs = bootstrap.get().runs
    out = []
    for a in payload.alerts:
        labels = {**payload.commonLabels, **a.labels}
        fp = a.fingerprint or hashlib.sha256(repr(sorted(labels.items())).encode()).hexdigest()[:16]
        row: dict[str, Any] = {"fingerprint": fp, "alertname": labels.get("alertname")}
        dataset = route(labels)
        if a.status != "firing":
            out.append({**row, "outcome": "ignored_resolved"})
            continue
        if dataset is None:
            out.append({**row, "outcome": "unrouted", "note": "no route in config/alerts.yaml matches these labels"})
            continue
        claim = f"alert:{fp}:{a.startsAt}"
        trigger = {
            "source": "alertmanager",
            "alertname": labels.get("alertname"),
            "labels": labels,
            "summary": a.annotations.get("summary", "")[:300],
            "starts_at": a.startsAt,
            "fingerprint": fp,
            "routing": "demo: alert labels -> recorded replay (config/alerts.yaml); live runs not wired yet",
        }
        try:
            started = runs.start({"source": "fixture", "dataset": dataset}, ALERTMANAGER, trigger=trigger, claim=claim)
            out.append({**row, "outcome": "started", "run_id": started["run_id"], "dataset": dataset})
        except ConcurrencyConflict:
            out.append({**row, "outcome": "duplicate", "run_id": _claimed_run(claim), "dataset": dataset})
    return JSONResponse({"alerts": out}, status_code=202)


# ---- Slack (roadmap #2) ---------------------------------------------------------------------------------------------


def _mrkdwn(text: Any) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _section(text: str) -> dict[str, Any]:
    return {"type": "section", "text": {"type": "mrkdwn", "text": text[:2900]}}


def _target(t: Any) -> str:
    return f"{t.get('kind')}/{t.get('name')}" if isinstance(t, dict) else str(t or "unknown target")


def _line(e: dict[str, Any], doc: dict[str, Any]) -> str | None:
    t, p, who = e["type"], e.get("payload") or {}, e.get("actor")
    iid = doc["incident_id"]
    if t == "incident_detected":
        return f":red_circle: *{p.get('severity') or 'SEV-?'}* `{p.get('service')}` incident *{iid}* detected"
    if t == "cause_attributed":
        c = (p.get("candidates") or [{}])[0]
        what = f"*{_mrkdwn(c.get('mechanism'))}* on `{_mrkdwn(_target(c.get('target')))}`"
        return f":robot_face: Agent proposes {what} (needs human review)"
    if t == "cause_declined":
        return f":robot_face: Agent declined to name a cause: {_mrkdwn(p.get('reason'))}"
    if t in ("attribution_confirmed", "human_corrected"):
        return f":white_check_mark: Cause {'confirmed' if t == 'attribution_confirmed' else 'corrected'} by *{who}*"
    if t in ("approval_granted", "approval_rejected"):
        verb = "approved" if t == "approval_granted" else "rejected"
        digest = str(p.get("plan_digest"))[:12]
        return f":thumbsup: Plan digest `{digest}` {verb} by *{who}*: {_mrkdwn(p.get('rationale'))}"
    if t == "action_executed":
        return f":gear: Action applied ({_mrkdwn(p.get('outcome'))}); recovery not claimed until verified"
    if t == "recovery_verified":
        v = p.get("verification") or {}
        return (
            f":white_check_mark: Verified: cause removed={v.get('cause_removed')}, symptom resolved="
            f"{v.get('symptom_resolved')}, held={v.get('hold')} ({v.get('provenance')} data)"
        )
    if t == "verification_failed":
        return f":warning: Verification failed: {_mrkdwn(p.get('reason'))}"
    if t == "incident_escalated":
        return f":rotating_light: Escalated: {_mrkdwn(p.get('reason'))}"
    if t == "incident_resolved":
        return f":checkered_flag: Closed by *{who}*: {_mrkdwn(p.get('rationale'))}"
    return None


def _approval_blocks(e: dict[str, Any], doc: dict[str, Any]) -> list[dict[str, Any]]:
    p, iid = e.get("payload") or {}, doc["incident_id"]
    req = doc.get("approval_request") or {}
    granted = {a.get("plan_digest") for a in doc.get("approvals") or []}
    still_open = req.get("plan_digest") == p.get("plan_digest") and p.get("plan_digest") not in granted
    rung = ((doc.get("plan") or {}).get("actions") or [{}])[0]
    text = (
        f":raised_hand: *Approval needed* ({p.get('approver_role')}) for *{rung.get('rung')}* on "
        f"`{_mrkdwn(_target(rung.get('target')))}`, plan digest `{str(p.get('plan_digest'))[:12]}`\n"
        + "\n".join(f"• {_mrkdwn(r)}" for r in (p.get("reasons") or [])[:4])
    )
    blocks = [_section(text)]
    if still_open:
        value = json.dumps({"incident_id": iid, "plan_digest": p["plan_digest"]})
        button = {"type": "button", "value": value}
        blocks.append(
            {
                "type": "actions",
                "block_id": f"approve:{iid}",
                "elements": [
                    {
                        **button,
                        "action_id": "approve",
                        "style": "primary",
                        "text": {"type": "plain_text", "text": "Approve exact digest"},
                    },
                    {
                        **button,
                        "action_id": "reject",
                        "style": "danger",
                        "text": {"type": "plain_text", "text": "Reject"},
                    },
                ],
            }
        )
    else:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "_request closed_"}]})
    return blocks


@router.get("/integrations/slack/demo/channel")
def slack_demo_channel(actor: DemoActor, limit: int = 15) -> dict:
    """DEMO stand-in for a Slack channel: Block Kit messages built from recent incidents' event logs."""
    cap.require(actor, "read")
    svc = bootstrap.get()
    messages = []
    for row in svc.store.incidents({"limit": max(1, min(limit, 50)), "offset": 0}):
        iid = row["incident_id"]
        doc = svc.queries.incident(iid)
        for e in svc.store.events(f"incident:{iid}"):
            if e["type"] == "approval_requested":
                blocks = _approval_blocks(e, doc)
            elif (text := _line(e, doc)) is not None:
                blocks = [_section(text)]
            else:
                continue
            messages.append(
                {
                    "ts": e["occurred_at"],
                    "incident_id": iid,
                    "event": e["type"],
                    "text": blocks[0]["text"]["text"],
                    "blocks": blocks,
                }
            )
    messages.sort(key=lambda m: (m["ts"], m["incident_id"]))
    return {
        "channel": "#incidents (demo)",
        "messages": messages[-200:],
        "label": "DEMO Slack channel: real Block Kit format, rendered here instead of a Slack workspace",
    }


def _slack_users() -> dict[str, dict[str, Any]]:
    return dict((config_yaml.load("chat").get("slack") or {}).get("users") or {})


def _sign(secret: str, ts: str, raw: bytes) -> str:
    return "v0=" + hmac.new(secret.encode(), f"v0:{ts}:".encode() + raw, hashlib.sha256).hexdigest()


def _verify_slack(raw: bytes, ts: str | None, sig: str | None, secret: str) -> None:
    try:
        fresh = abs(time.time() - int(ts or "")) <= SLACK_WINDOW_S
    except ValueError:
        fresh = False
    if not fresh or not hmac.compare_digest(_sign(secret, str(ts), raw).encode(), (sig or "").encode()):
        raise DomainError("UNAUTHENTICATED", "Slack signature invalid or request older than 5 minutes")


def handle_interaction(raw: bytes, ts: str | None, sig: str | None, secret: str) -> dict[str, Any]:
    """Verified Slack block_actions -> the same `approve` command the UI sends, as the mapped human."""
    _verify_slack(raw, ts, sig, secret)
    try:
        payload = json.loads(urllib.parse.parse_qs(raw.decode())["payload"][0])
        action = payload["actions"][0]
        value = json.loads(action["value"])
        slack_user = str(payload["user"]["id"])
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise DomainError("VALIDATION_ERROR", "not a Slack block_actions payload") from exc
    who = _slack_users().get(slack_user)
    if not who:
        return {"text": f"Refused: Slack user {slack_user} is not mapped to a CHA-BAGAN identity (config/chat.yaml)."}
    decision = action.get("action_id")
    if decision not in ("approve", "reject"):
        return {"text": f"Refused: unknown action {decision!r}."}
    actor = Actor(str(who["user"]), str(who["role"]), who.get("service"))
    cmd = {
        "type": "approve",
        "incident_id": str(value.get("incident_id")),
        "plan_digest": str(value.get("plan_digest")),
        "decision": decision,
        "rationale": f"{decision} via Slack by {slack_user} ({actor.id})",
        "idempotency_key": f"slack:{slack_user}:{action.get('action_ts') or payload.get('trigger_id')}",
    }
    try:
        res = bootstrap.get().commands.dispatch(cmd, actor)
    except DomainError as exc:
        return {"text": f"Refused ({exc.code}): {exc.message}", "error": exc.code}
    if res.status_code >= 400:
        body = res.body if isinstance(res.body, dict) else {}
        return {"text": f"Refused ({body.get('error')}): {body.get('message')}", "error": body.get("error")}
    verb = "Approved" if decision == "approve" else "Rejected"
    return {"text": f"{verb} plan digest {cmd['plan_digest'][:12]} as {actor.id} ({actor.role})."}


@router.post("/integrations/slack/interactions")
async def slack_interactions(request: Request) -> JSONResponse:
    secret = os.environ.get("SLACK_SIGNING_SECRET")
    if not secret:
        raise DomainError("DEGRADED_DEPENDENCY", "Slack interactions disabled", "Set SLACK_SIGNING_SECRET on the API.")
    raw = await request.body()
    h = request.headers
    out = await run_in_threadpool(  # the command service blocks on the store
        handle_interaction, raw, h.get("x-slack-request-timestamp"), h.get("x-slack-signature"), secret
    )
    return JSONResponse(out)


class DemoClick(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_id: str
    value: str


@router.post("/integrations/slack/demo/click")
def slack_demo_click(body: DemoClick, actor: DemoActor) -> dict:
    """DEMO stand-in for Slack sending a button click: the demo identity's mapped Slack user, the real payload shape,
    signed and passed through the same verification as POST /integrations/slack/interactions."""
    users = _slack_users()
    slack_user = next((u for u, w in users.items() if w.get("user") == actor.id and w.get("role") == actor.role), None)
    if slack_user is None:
        raise DomainError("FORBIDDEN_ROLE", f"{actor.id} has no Slack user in config/chat.yaml")
    action = {"type": "button", "action_id": body.action_id, "value": body.value, "action_ts": f"{time.time():.6f}"}
    payload = {
        "type": "block_actions",
        "user": {"id": slack_user, "username": actor.id},
        "trigger_id": secrets.token_hex(6),
        "actions": [action],
    }
    raw = urllib.parse.urlencode({"payload": json.dumps(payload)}).encode()
    ts = str(int(time.time()))
    secret = os.environ.get("SLACK_SIGNING_SECRET") or _DEMO_SECRET
    return {
        **handle_interaction(raw, ts, _sign(secret, ts, raw), secret),
        "slack_user": slack_user,
        "signature_verified": True,
    }
