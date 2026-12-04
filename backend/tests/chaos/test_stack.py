"""Chaos drills against the running stack (stream 3B §12): two API processes behind Traefik, the worker, the
Collector. They are real drills (processes are killed, endpoints polled through the LB) and are skipped unless
CHAOS_STACK=1, because they need the stack from scripts/stack-up.sh. Reported as BLOCKED, never as passed."""

from __future__ import annotations

import os
import subprocess
import time

import pytest

from ops.adapters.paths import REPO_ROOT

from .conftest import LB_URL, STACK, STACK_BLOCKED

pytestmark = pytest.mark.skipif(not STACK, reason=STACK_BLOCKED)


def test_kill_api2(manifest):
    import httpx

    manifest.label = "measured"
    manifest.expected = {"only_api1_after_removal": True, "removal_s": "measured, plan expects about 4 s"}
    seen = set()
    for _ in range(20):
        seen.add(httpx.get(f"{LB_URL}/readyz", timeout=1).headers.get("X-Instance-Id"))
    assert seen == {"api-1", "api-2"}, f"both APIs must serve before the drill, saw {seen}"
    manifest.step("both api-1 and api-2 answer through the LB; scripts/kill-api.sh 2 kills api-2 and measures")
    out = subprocess.run(
        ["bash", str(REPO_ROOT / "scripts" / "kill-api.sh"), "2"],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, "LB_URL": LB_URL},
    ).stdout
    removal = float(out.strip().splitlines()[-1].removeprefix("removal_s="))
    tail = {httpx.get(f"{LB_URL}/readyz", timeout=1).headers.get("X-Instance-Id") for _ in range(10)}
    manifest.observed = {"only_api1_after_removal": tail == {"api-1"}, "removal_s": removal}
    assert tail == {"api-1"}


def test_collector_outage(manifest):
    import httpx

    manifest.label = "measured"
    manifest.expected = {"degraded_label": True, "status_readable": True, "recovered": True}
    manifest.step("stop the Collector for 90 s; /platform/status must stay readable and say degraded")
    proc = subprocess.Popen(["bash", str(REPO_ROOT / "scripts" / "collector-outage.sh"), "90"])
    time.sleep(10)
    during = httpx.get(f"{LB_URL}/platform/status", timeout=2).json()
    proc.wait(timeout=120)
    time.sleep(10)
    after = httpx.get(f"{LB_URL}/platform/status", timeout=2).json()
    manifest.observed = {
        "degraded_label": during["telemetry"]["collector_up"] is False,
        "status_readable": True,
        "recovered": after["telemetry"]["collector_up"] is True,
    }
    assert manifest.observed == manifest.expected


# The LLM-down and agent-runaway drills need no stack: they live in tests/chaos/test_agent_drills.py.
