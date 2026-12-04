"""R12 verification (stream 3B §7): three independent facts, unknown is never success, post-action data only."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from ops.domain import verification as v

T0 = datetime(2026, 12, 2, 20, 5, tzinfo=UTC)
F = "trafficPolicy.connectionPool.tcp.maxConnections"


def win(minute: int, good: int, total: int = 6000, flags: str = "-") -> v.Window:
    start = T0 + timedelta(minutes=minute)
    return v.Window(start, start + timedelta(minutes=1), total, good, "simulated", flags)


@pytest.mark.parametrize(
    "live,desired,synced,expected",
    [
        ({F: "200"}, None, None, True),  # not Git-managed: live alone decides
        ({F: "20"}, None, None, False),
        (None, None, None, None),  # cannot observe live state
        ({F: "200"}, {F: "20"}, True, False),  # Git still holds the cause: a controller will revert
        ({F: "200"}, {F: "200"}, None, None),  # sync not confirmed yet
        ({F: "200"}, {F: "200"}, True, True),
    ],
)
def test_cause_removed(live, desired, synced, expected):
    assert v.cause_removed({F: "200"}, live, desired, synced).value is expected


def test_symptom_uses_post_action_windows_only():
    windows = [win(-2, 5000), win(-1, 5100)]  # pre-action windows are bad but must be ignored
    assert v.symptom_resolved(windows, T0, 0.999, 100).value is None  # no post data: unknown, not resolved
    assert v.symptom_resolved([*windows, win(0, 6000)], T0, 0.999, 100).value is True
    assert v.symptom_resolved([*windows, win(0, 5000)], T0, 0.999, 100).value is False


def test_low_coverage_is_unknown():
    assert v.symptom_resolved([win(0, 50, total=50)], T0, 0.999, 100).value is None


def samples(*pairs, start=0):
    return [v.Sample(T0 + timedelta(minutes=start + i), c, s) for i, (c, s) in enumerate(pairs)]


def test_hold_needs_the_full_duration():
    held, regressed = v.hold(samples(*[(True, True)] * 3), timedelta(minutes=5))
    assert held.value is None and not regressed
    held, _ = v.hold(samples(*[(True, True)] * 6), timedelta(minutes=5))
    assert held.value is True


def test_regression_during_hold_is_detected():
    held, regressed = v.hold(samples((True, True), (True, True), (False, True)), timedelta(minutes=5))
    assert held.value is False and regressed


def test_required_hold_outlasts_controllers():
    argo = {"name": "argocd", "self_heal": True, "self_heal_backoff_seconds": [2, 6, 18, 54, 162, 300]}
    assert v.required_hold([argo]) == timedelta(seconds=300) + v.HOLD_MARGIN
    assert v.required_hold([{"name": "flux", "interval": "10m"}]) == timedelta(minutes=12)
    assert v.required_hold([]) == v.DEFAULT_HOLD
    with pytest.raises(ValueError):
        v.parse_duration("10 minutes")


def test_verdicts_and_failure_routes():
    yes, no, unk = v.Finding(True, "y"), v.Finding(False, "n"), v.Finding(None, "?")
    assert v.verdict(yes, yes, yes).outcome == v.VERIFIED
    assert v.verdict(yes, unk, unk).outcome == v.PENDING  # a 200 or a receipt is not recovery
    m = v.verdict(yes, v.Finding(False, "n", {"response_flags": "UO"}), no)
    assert v.failure_route(m)[0] == v.REPLAN_LOAD_SHED  # M: no second revert
    h = v.verdict(yes, v.Finding(False, "n", {"response_flags": "UH"}), no)
    assert v.failure_route(h)[0] == v.ESCALATE  # H: the restored value is itself broken
    g = v.verdict(no, yes, no, regressed=True)
    assert v.failure_route(g)[0] == v.REPLAN
