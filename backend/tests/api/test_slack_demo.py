"""Chat approvals (roadmap #2), demo Slack. The channel is Slack Block Kit built from the event log; the Approve button
reaches POST /integrations/slack/interactions exactly as Slack would send it (form-encoded `payload`, v0 HMAC-SHA256
signature over timestamp and body, 5-minute replay window). The Slack user is mapped to a human identity in
config/chat.yaml, and the approval is the same `approve` command the UI sends: capability matrix, exact digest."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import urllib.parse
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from support import fixture_facts as ff
from support.memory_store import MemoryStore

from ops.adapters import policy_config
from ops.adapters.clock import FixedClock
from ops.domain.capabilities import Actor
from ops.entrypoints import bootstrap
from ops.entrypoints.api import app

client = TestClient(app)
SECRET = "test-signing-secret"
PLAT_SLACK, SRE_SLACK, STRANGER = "U0RAHIM", "U0ALICE", "U0NOBODY"
SRE_HDR = {"X-Demo-User": "alice.sre", "X-Demo-Role": "sre"}
PLAT_HDR = {"X-Demo-User": "rahim.platform", "X-Demo-Role": "platform"}


@pytest.fixture
def svc(monkeypatch):
    monkeypatch.setenv("SLACK_SIGNING_SECRET", SECRET)
    s = bootstrap.build(MemoryStore(), FixedClock(datetime(2026, 12, 4, 4, 0, tzinfo=UTC)), policy_config.load())
    bootstrap.override(s)
    yield s
    bootstrap.override(None)


def awaiting(svc) -> tuple[str, str]:
    """corrected/A confirmed and planned: roll_back on a DestinationRule needs a platform approval."""
    cmds = svc.commands
    iid = cmds.dispatch(ff.open_command(ff.compact_doc("corrected/A")), Actor("pipeline", "system")).body["incident_id"]
    cause = ff.compact_cause("corrected/A", "a41f9c2")
    cmds.dispatch(
        {"type": "propose_attribution", "incident_id": iid, "decision": "propose", "candidates": [cause]},
        Actor("agent", "agent"),
    )
    sre = Actor("alice.sre", "sre")
    cmds.dispatch(
        {
            "type": "review_attribution",
            "incident_id": iid,
            "decision": "confirm",
            "candidate_id": "C1",
            "rationale": "fits",
        },
        sre,
    )
    plan = cmds.dispatch({"type": "propose_plan", "incident_id": iid}, sre).body
    assert plan["combined"] == "AWAITING_APPROVAL"
    return iid, plan["digest"]


def signed(payload: dict, *, secret=SECRET, ts: int | None = None) -> tuple[bytes, dict]:
    body = urllib.parse.urlencode({"payload": json.dumps(payload)}).encode()
    stamp = str(ts if ts is not None else int(time.time()))
    sig = "v0=" + hmac.new(secret.encode(), f"v0:{stamp}:".encode() + body, hashlib.sha256).hexdigest()
    headers = {
        "X-Slack-Request-Timestamp": stamp,
        "X-Slack-Signature": sig,
        "Content-Type": "application/x-www-form-urlencoded",
    }
    return body, headers


def click(user: str, iid: str, digest: str, action="approve") -> dict:
    return {
        "type": "block_actions",
        "user": {"id": user, "username": user},
        "trigger_id": "t-1",
        "actions": [
            {
                "type": "button",
                "action_id": action,
                "action_ts": str(time.time()),
                "value": json.dumps({"incident_id": iid, "plan_digest": digest}),
            }
        ],
    }


def approvals(svc, iid):
    return [e for e in svc.store.events(f"incident:{iid}") if e["type"] in ("approval_granted", "approval_rejected")]


def test_channel_shows_the_pending_approval_with_buttons(svc, fixtures_present):
    iid, digest = awaiting(svc)
    ch = client.get("/integrations/slack/demo/channel", headers=SRE_HDR).json()
    assert "demo" in ch["label"].lower()
    msgs = [m for m in ch["messages"] if m["incident_id"] == iid]
    assert any("detected" in m["text"] for m in msgs)
    asks = [b for m in msgs for b in m["blocks"] if b["type"] == "actions"]
    assert len(asks) == 1
    buttons = {e["action_id"]: e for e in asks[0]["elements"]}
    assert set(buttons) == {"approve", "reject"} and buttons["approve"]["style"] == "primary"
    assert json.loads(buttons["approve"]["value"]) == {"incident_id": iid, "plan_digest": digest}


def test_signed_click_approves_as_the_mapped_human(svc, fixtures_present):
    iid, digest = awaiting(svc)
    body, headers = signed(click(PLAT_SLACK, iid, digest))
    r = client.post("/integrations/slack/interactions", content=body, headers=headers)
    assert r.status_code == 200 and "approved" in r.json()["text"].lower()
    (ev,) = approvals(svc, iid)
    assert ev["type"] == "approval_granted" and (ev["actor"], ev["role"]) == ("rahim.platform", "platform")
    assert "Slack" in ev["payload"]["rationale"]
    ch = client.get("/integrations/slack/demo/channel", headers=SRE_HDR).json()
    assert not [b for m in ch["messages"] if m["incident_id"] == iid for b in m["blocks"] if b["type"] == "actions"]


def test_role_rules_still_apply_through_chat(svc, fixtures_present):
    iid, digest = awaiting(svc)
    body, headers = signed(click(SRE_SLACK, iid, digest))  # a mesh change needs platform
    r = client.post("/integrations/slack/interactions", content=body, headers=headers)
    assert r.status_code == 200 and "FORBIDDEN_ROLE" in r.json()["text"]
    body, headers = signed(click(STRANGER, iid, digest))
    assert "not mapped" in client.post("/integrations/slack/interactions", content=body, headers=headers).json()["text"]
    assert approvals(svc, iid) == []


@pytest.mark.parametrize("tamper", ["secret", "stale", "body"])
def test_bad_signature_or_stale_request_is_401(svc, fixtures_present, tamper):
    iid, digest = awaiting(svc)
    if tamper == "secret":
        body, headers = signed(click(PLAT_SLACK, iid, digest), secret="wrong")
    elif tamper == "stale":
        body, headers = signed(click(PLAT_SLACK, iid, digest), ts=int(time.time()) - 600)
    else:
        body, headers = signed(click(PLAT_SLACK, iid, digest))
        body = body.replace(b"approve", b"APPROVE")
    r = client.post("/integrations/slack/interactions", content=body, headers=headers)
    assert r.status_code == 401 and approvals(svc, iid) == []


def test_interactions_disabled_without_a_signing_secret(svc, monkeypatch, fixtures_present):
    iid, digest = awaiting(svc)
    monkeypatch.delenv("SLACK_SIGNING_SECRET")
    body, headers = signed(click(PLAT_SLACK, iid, digest))
    assert client.post("/integrations/slack/interactions", content=body, headers=headers).status_code == 503


def test_demo_click_goes_through_the_same_signed_path(svc, monkeypatch, fixtures_present):
    monkeypatch.delenv("SLACK_SIGNING_SECRET")  # the demo signs with its own per-process secret
    iid, digest = awaiting(svc)
    value = json.dumps({"incident_id": iid, "plan_digest": digest})
    r = client.post("/integrations/slack/demo/click", json={"action_id": "approve", "value": value}, headers=PLAT_HDR)
    assert r.status_code == 200 and "approved" in r.json()["text"].lower()
    assert r.json()["slack_user"] == PLAT_SLACK and r.json()["signature_verified"] is True
    (ev,) = approvals(svc, iid)
    assert ev["actor"] == "rahim.platform"
