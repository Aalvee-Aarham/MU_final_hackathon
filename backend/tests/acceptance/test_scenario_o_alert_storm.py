"""Scenario O (alert storm): many services alert within a minute; expected "one incident with one upstream cause".
The organisers hold O's ground truth, so this asserts the shape only: the run opens exactly one incident and the
proposal names a single cause on a service upstream of the alerting edge (not the edge service itself)."""

from __future__ import annotations

import pytest
from support.worker_env import SRE, make

pytestmark = pytest.mark.usefixtures("fixtures_present")


def test_alert_storm_opens_one_incident_with_one_upstream_cause(tmp_path):
    env = make(tmp_path)
    env.svc.runs.start({"source": "fixture", "dataset": "advanced/O"}, SRE)
    env.worker().drain()
    items = env.svc.queries.incidents({"limit": 100})["items"]
    assert len(items) == 1, [i["service"] for i in items]
    doc = env.doc(items[0]["incident_id"])
    cands = [c for p in doc["attribution"]["proposals"] for c in p["candidates"]]
    assert len(cands) == 1
    assert cands[0]["target"]["name"] != doc["service"]  # the cause sits upstream, not on the alerting service
