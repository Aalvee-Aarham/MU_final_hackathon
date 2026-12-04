"""Simulated plant (stream 3B §6, D16): calibrated from stored data, seeded and deterministic, controller models,
fixture-shaped Prometheus exposition, every output labelled simulated."""

from __future__ import annotations

import copy
import urllib.request
from datetime import UTC, datetime

import pytest

from ops.adapters.remediation.plant import exporter, model

T0 = datetime(2026, 12, 2, 20, 5, tzinfo=UTC)  # 02:05 BST, the decision time of the fixtures
BAD = {model.MAX_CONNECTIONS: "20", model.MAX_PENDING: "10"}
GOOD = {model.MAX_CONNECTIONS: "200", model.MAX_PENDING: "1024"}
A_STATS = {"total": 30000, "errors": 4260, "max_attempt": 1, "seconds": 300}  # corrected A request rows


def plant(controllers=(), windows=(), desired=None, live=BAD, seed=7):
    return model.new_state(incident_id="I", seed=seed, start=T0, target={"repository": "infra/mesh",
                                                                         "path": "dr/ledger.yaml"},
                           live=live, desired=desired, calibration=model.calibrate(BAD, GOOD, A_STATS),
                           controllers=controllers, sync_windows=windows)


def test_calibration_reproduces_the_observed_rate_and_predicts_the_previous_config():
    cal = model.calibrate(BAD, GOOD, A_STATS)
    assert cal["capacity_current"] == 30 and cal["capacity_previous"] == 1224
    assert cal["predicted_previous_reject"] == 0.0
    s = plant()
    rates = [1 - w["good"] / w["total"] for w in model.tick(s, 30)]
    assert sum(rates) / len(rates) == pytest.approx(0.142, abs=0.005)  # reproduces corrected A's 14.2 %


def test_unidentifiable_demand_emits_nothing():
    assert model.calibrate(BAD, GOOD, {"total": 100, "errors": 0, "max_attempt": 1, "seconds": 60})["demand"] is None
    assert model.calibrate(BAD, GOOD, None)["demand"] is None
    s = model.new_state(incident_id="I", seed=1, start=T0, target={}, live=BAD, desired=None,
                        calibration=model.calibrate(BAD, GOOD, None), controllers=(), sync_windows=())
    assert model.tick(s, 5) == []  # no fabricated windows


def test_zero_connections_means_no_healthy_upstream():
    assert model.capacity({model.MAX_CONNECTIONS: "0"}) == 0
    s = plant(live={model.MAX_CONNECTIONS: "0"})
    w = model.tick(s, 1)[0]
    assert (w["good"], w["response_flags"]) == (0, "UH")


def test_seeded_runs_are_identical_and_seeds_differ():
    a, b, c = plant(seed=7), plant(seed=7), plant(seed=8)
    assert model.tick(a, 10) == model.tick(b, 10)
    assert model.tick(plant(seed=7), 10) != model.tick(c, 10)


def test_override_is_idempotent_per_key():
    s = plant()
    r1 = model.apply_override(s, [{"path": model.MAX_CONNECTIONS, "desired": "200"}], "K", T0)
    s["live"][model.MAX_CONNECTIONS] = "99"
    assert model.apply_override(s, [{"path": model.MAX_CONNECTIONS, "desired": "200"}], "K", T0) == r1
    assert s["live"][model.MAX_CONNECTIONS] == "99"  # the replayed key did not write again


def test_argo_self_heal_reverts_an_out_of_band_fix_with_backoff():
    argo = {"name": "argocd", "path": "infra/mesh", "self_heal": True, "self_heal_backoff_seconds": [2, 6, 18]}
    s = plant(controllers=[argo], desired=dict(BAD))
    model.apply_override(s, [{"path": k, "desired": v} for k, v in GOOD.items()], "K", T0)
    windows = model.tick(s, 3)
    assert windows[0]["live"] == BAD and s["reverts"] == 1
    assert s["controller_events"][0]["event"] == "self-heal"


def test_flux_reconciles_on_its_interval():
    flux = {"name": "flux", "path": "infra/mesh", "interval": "10m"}
    s = plant(controllers=[flux], desired=dict(BAD))
    model.apply_override(s, [{"path": k, "desired": v} for k, v in GOOD.items()], "K", T0)
    live = [w["live"][model.MAX_CONNECTIONS] for w in model.tick(s, 11)]
    assert live[:9] == ["200"] * 9 and live[9] == "20"  # reverted at T+10 min


def test_deny_window_defers_sync_until_it_ends():
    argo = {"name": "argocd", "path": "infra/mesh", "self_heal": True}
    deny = {"controller": "argocd", "kind": "deny", "schedule": "0 1 * * *", "duration": "3h",
            "timezone": "Asia/Dhaka"}
    s = plant(controllers=[argo], windows=[deny], desired=dict(BAD))
    model.set_desired(s, GOOD, "merge-sha")
    windows = model.tick(s, 180)
    synced_at = next(w["end"] for w in windows if w["synced"])
    assert synced_at >= "2026-12-02T22:00:00+00:00"  # not before 04:00 BST
    skips = [e for e in s["controller_events"] if e["event"] == "sync-skipped"]
    assert len(skips) == 1 and skips[0]["until"] == "2026-12-03T04:00:00+06:00"


def test_drill_flag_drives_only_the_plant():
    s = plant(live=GOOD)
    s["flags"] = {"payout_failure": 0.5}
    w = model.tick(s, 1)[0]
    assert 0.45 < 1 - w["good"] / w["total"] < 0.55


def test_exporter_serves_fixture_shaped_simulated_series():
    s = plant()
    model.tick(s, 2)
    text = exporter.render([copy.deepcopy(s)])
    assert 'istio_requests_total{destination_service="unknown",incident_id="I",provenance="simulated"' in text
    server = exporter.serve(lambda: [s], port=0)
    try:
        port = server.server_address[1]
        body = urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=2).read().decode()
        assert "chabagan_plant_reject_fraction" in body
    finally:
        server.shutdown()
