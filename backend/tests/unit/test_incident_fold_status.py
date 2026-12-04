"""Regression: only a lifecycle state in an event's "to" moves the incident. A provider_fallback event once carried the
model name in "to"; the fold set status='openai/gpt-oss-120b' and every later command crashed (`Status(...)`)."""

from ops.domain import incident


def ev(t: str, **p):
    return {"type": t, "payload": p, "occurred_at": "2026-12-03T02:05:00+06:00", "actor": "system"}


def test_a_non_status_to_never_changes_the_status():
    events = [
        ev("stage_started", to="ATTRIBUTING", stage="attribute"),
        ev("provider_fallback", **{"from": "qwen/qwen3.8-27b", "to": "openai/gpt-oss-120b"}),  # stored before the fix
        ev("provider_fallback", from_model="qwen/qwen3.8-27b", to_model="openai/gpt-oss-120b"),
    ]
    assert incident.fold("INC-x", events)["status"] == "ATTRIBUTING"
