"""The fold must tolerate a non-lifecycle "to" in an event payload (2026-12-04 field bug).

An advanced/I run exhausted the primary model's keys, the LLM chain emitted `provider_fallback`
with `"to": "openai/gpt-oss-120b"` (the fallback *model*, not a status), and the fold stored it as
the incident status. The next command then died with `ValueError: 'openai/gpt-oss-120b' is not a
valid Status`, stopping the attribute stage. The fold may only move the status on a real Status
value; a diagnostic event with another "to" meaning must leave the status untouched.
"""

from ops.domain.incident import fold

DETECTED = {
    "type": "incident_detected",
    "actor": "worker",
    "occurred_at": "2026-12-04T17:40:00+00:00",
    "payload": {
        "service": "payments-api",
        "severity": "SEV-1",
        "decision_time": "2026-12-03T02:05:00+06:00",
        "opened_at": "2026-12-04T17:40:00+00:00",
        "autonomy": "L1",
        "run_id": "R-test",
        "to": "DETECTED",
    },
}


def test_provider_fallback_to_is_not_a_status():
    state = fold(
        "INC-test",
        [
            DETECTED,
            {
                "type": "provider_fallback",
                "actor": "worker",
                "payload": {"from": "qwen/qwen3.8-27b", "to": "openai/gpt-oss-120b", "reason": "rate_limited"},
            },
        ],
    )
    assert state["status"] == "DETECTED"  # the model name never became the incident status


def test_real_transitions_still_move_the_status():
    state = fold(
        "INC-test",
        [
            DETECTED,
            {"type": "cause_declined", "actor": "agent", "payload": {"to": "NEEDS_REVIEW"}},
        ],
    )
    assert state["status"] == "NEEDS_REVIEW"
