"""IncidentCommand end to end on the in-memory store test double (R2 confirm, R4, R5, R6 closure).

The same command service runs against PostgreSQL in tests/integration (skipped without DATABASE_URL)."""

from __future__ import annotations

import threading
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from support import fixture_facts as ff
from support.memory_store import MemoryStore

from ops.adapters import policy_config
from ops.adapters.clock import FixedClock
from ops.application import projections
from ops.domain.capabilities import Actor
from ops.domain.errors import DomainError
from ops.entrypoints import bootstrap

POLICY = policy_config.load()
SYS, AGENT = Actor("pipeline", "system"), Actor("agent", "agent")
SRE, PLAT = Actor("sre.rahim", "sre"), Actor("platform.nadia", "platform")
MGR, OWNER = Actor("mgr.lima", "manager"), Actor("owner.kyc", "owner", "kyc-service")


@pytest.fixture
def env():
    store, clock = MemoryStore(), FixedClock(datetime(2026, 12, 4, 4, 0, tzinfo=UTC))
    return store, clock, bootstrap.build(store, clock, POLICY)


def err(fn, *a, **kw) -> DomainError:
    with pytest.raises(DomainError) as e:
        fn(*a, **kw)
    return e.value


def types(store, iid):
    return [e["type"] for e in store.events(f"incident:{iid}")]


def attributed(svc, name="corrected/A", commit="a41f9c2", cand=None, **open_kw) -> str:
    doc = ff.compact_doc(name)
    iid = svc.commands.dispatch(ff.open_command(doc, **open_kw), SYS).body["incident_id"]
    c = cand or ff.compact_cause(name, commit)
    svc.commands.dispatch(
        {"type": "propose_attribution", "incident_id": iid, "decision": "propose", "candidates": [c]}, AGENT
    )
    svc.commands.dispatch(
        {
            "type": "review_attribution",
            "incident_id": iid,
            "decision": "confirm",
            "candidate_id": c["candidate_id"],
            "rationale": "evidence matches",
        },
        SRE,
    )
    return iid


def plan(svc, iid, **kw):
    return svc.commands.dispatch({"type": "propose_plan", "incident_id": iid, **kw}, SRE).body


def execute(svc, iid, p, key="K-1", actor=SRE):
    return svc.commands.dispatch(
        {
            "type": "execute",
            "incident_id": iid,
            "plan_id": p["plan_id"],
            "action_id": p["guard_results"][0]["action_id"],
            "idempotency_key": key,
        },
        actor,
    )


def approve(svc, iid, p, actor=PLAT, **kw):
    return svc.commands.dispatch(
        {
            "type": "approve",
            "incident_id": iid,
            "plan_digest": p["digest"],
            "rationale": "reviewed diff and evidence",
            **kw,
        },
        actor,
    )


def receipt(svc, iid, p, outcome="applied"):
    return svc.commands.dispatch(
        {
            "type": "record_execution",
            "incident_id": iid,
            "action_id": p["guard_results"][0]["action_id"],
            "outcome": outcome,
            "receipt": {"applied": True},
        },
        SYS,
    )


def verify(svc, iid, cause=True, symptom=True, hold=True):
    return svc.commands.dispatch(
        {
            "type": "record_verification",
            "incident_id": iid,
            "cause_removed": cause,
            "symptom_resolved": symptom,
            "hold": hold,
            "provenance": "simulated",
            "evidence": ["plant:w1"],
            "budget": {"consumed_fraction": 0.016},
        },
        SYS,
    )


# ---- the corrected-A vertical slice ---------------------------------------------------------------------------


def test_corrected_a_slice_held_approved_executed_verified_closed(env, fixtures_present):
    store, _, svc = env
    iid = attributed(svc)
    p = plan(svc, iid)
    assert (p["combined"], p["status"]) == ("AWAITING_APPROVAL", "AWAITING_APPROVAL")
    rec = next(r for r in p["guard_results"][0]["results"] if r["guard"] == "human_recency")
    assert rec["detail"]["age"] == "10:00" and rec["detail"]["principal"] == "farhana.akter@kolapata.example"

    e = err(execute, svc, iid, p)
    assert e.code == "APPROVAL_MISSING" and "platform" in e.message and "10:00" in e.detail
    assert err(approve, svc, iid, p, actor=SRE).code == "FORBIDDEN_ROLE"  # mesh object: platform approves
    approve(svc, iid, p)

    r = execute(svc, iid, p)
    assert (r.status_code, r.body["status"], r.body["incident_status"]) == (202, "queued", "EXECUTING")
    rows = store.data["outbox"]
    assert len(rows) == 1 and rows[0]["kind"] == "execute_action" and rows[0]["payload"]["idempotency_key"] == "K-1"

    receipt(svc, iid, p)
    assert svc.queries.incident(iid)["status"] == "VERIFYING"  # an applied action is not recovery
    assert (
        err(svc.commands.dispatch, {"type": "close", "incident_id": iid, "rationale": "x"}, SRE).code
        == "VERIFICATION_REQUIRED"
    )
    verify(svc, iid)
    assert (
        err(svc.commands.dispatch, {"type": "close", "incident_id": iid, "rationale": "x"}, PLAT).code
        == "FORBIDDEN_ROLE"
    )
    done = svc.commands.dispatch({"type": "close", "incident_id": iid, "rationale": "recovered and held"}, SRE)
    assert done.body["status"] == "RESOLVED"
    assert done.body["closure"]["verification_provenance"] == "simulated"
    assert done.body["closure"]["budget"] == {"consumed_fraction": 0.016}

    t = types(store, iid)
    order = [
        "incident_detected",
        "cause_attributed",
        "attribution_confirmed",
        "plan_proposed",
        "approval_requested",
        "approval_granted",
        "action_accepted",
        "action_executed",
        "recovery_verified",
        "incident_resolved",
    ]
    assert [x for x in t if x in order] == order
    assert t.count("action_refused") == 4  # every refusal is persisted even though the state did not change


def test_guard_preview_matches_the_real_plan_and_records_nothing(env, fixtures_present):
    store, _, svc = env
    doc = ff.compact_doc("corrected/A")
    iid = svc.commands.dispatch(ff.open_command(doc), SYS).body["incident_id"]
    assert svc.commands.guard_preview(iid)["preview"] is False  # no proposed cause yet
    c = ff.compact_cause("corrected/A", "a41f9c2")
    svc.commands.dispatch(
        {"type": "propose_attribution", "incident_id": iid, "decision": "propose", "candidates": [c]}, AGENT
    )
    before = types(store, iid)
    pv = svc.commands.guard_preview(iid)
    assert types(store, iid) == before  # read-only
    assert pv["preview"] is True and pv["combined"] == "AWAITING_APPROVAL"
    outcomes = {r["guard"]: r["outcome"] for r in pv["guard_results"][0]["results"]}
    assert outcomes["human_recency"] == "NEEDS_APPROVAL"
    svc.commands.dispatch(
        {
            "type": "review_attribution",
            "incident_id": iid,
            "decision": "confirm",
            "candidate_id": c["candidate_id"],
            "rationale": "ok",
        },
        SRE,
    )
    real = plan(svc, iid)
    assert {r["guard"]: r["outcome"] for r in real["guard_results"][0]["results"]} == outcomes
    assert svc.commands.guard_preview(iid)["preview"] is False  # a real plan supersedes the preview


def test_history_survives_a_restart(env, fixtures_present):
    store, clock, svc = env
    iid = attributed(svc)
    plan(svc, iid)
    restarted = bootstrap.build(store, clock, POLICY)  # a fresh process over the same shared store
    before, after = svc.queries.incident(iid), restarted.queries.incident(iid)
    assert after == before and after["status"] == "AWAITING_APPROVAL"


def test_projection_rebuild_checksum_matches_and_detects_tampering(env, fixtures_present):
    store, _, svc = env
    iid = attributed(svc)
    p = plan(svc, iid)
    approve(svc, iid, p)
    execute(svc, iid, p)
    assert projections.verify(store)["equal"] is True
    store.data["views"][iid]["status"] = "RESOLVED"
    report = projections.verify(store)
    assert report["equal"] is False and report["stored_checksum"] != report["rebuilt_checksum"]


# ---- idempotency (D14) ----------------------------------------------------------------------------------------


def ready_to_execute(svc):
    iid = attributed(svc)
    p = plan(svc, iid)
    approve(svc, iid, p)
    return iid, p


def test_same_key_same_payload_replays_without_a_second_effect(env, fixtures_present):
    store, _, svc = env
    iid, p = ready_to_execute(svc)
    first = execute(svc, iid, p)
    second = execute(svc, iid, p)
    assert (second.status_code, second.replayed, second.body["original"]) == (200, True, first.body)
    assert len(store.data["outbox"]) == 1
    assert types(store, iid).count("action_accepted") == 1 and types(store, iid).count("action_replayed") == 1


def test_same_key_different_payload_conflicts(env, fixtures_present):
    store, _, svc = env
    iid, p = ready_to_execute(svc)
    execute(svc, iid, p)
    e = err(
        svc.commands.dispatch,
        {
            "type": "execute",
            "incident_id": iid,
            "plan_id": p["plan_id"],
            "action_id": "INC-other",
            "idempotency_key": "K-1",
        },
        SRE,
    )
    assert e.code == "NOT_FOUND"  # step 2 (unknown action) is checked before step 3
    e = err(
        svc.commands.dispatch,
        {
            "type": "execute",
            "incident_id": iid,
            "plan_id": p["plan_id"],
            "action_id": p["guard_results"][0]["action_id"],
            "idempotency_key": "K-1",
            "note": "changed",
        },
        SRE,
    )
    assert e.code == "IDEMPOTENCY_KEY_REUSED"
    assert len(store.data["outbox"]) == 1


def test_replay_after_resolution_returns_the_original_not_a_transition_error(env, fixtures_present):
    _, _, svc = env
    iid, p = ready_to_execute(svc)
    first = execute(svc, iid, p)
    receipt(svc, iid, p)
    verify(svc, iid)
    svc.commands.dispatch({"type": "close", "incident_id": iid, "rationale": "done"}, SRE)
    again = execute(svc, iid, p)
    assert (again.status_code, again.body["status"]) == (200, "applied")  # the settled outcome of the first request
    assert {k: again.body["original"][k] for k in ("action_id", "idempotency_key")} == {
        k: first.body[k] for k in ("action_id", "idempotency_key")
    }


def test_a_refused_request_does_not_consume_its_key(env, fixtures_present):
    _, _, svc = env
    iid = attributed(svc)
    p = plan(svc, iid)
    assert err(execute, svc, iid, p, key="K-9").code == "APPROVAL_MISSING"
    approve(svc, iid, p)
    assert execute(svc, iid, p, key="K-9").status_code == 202


def test_concurrent_same_key_on_two_api_instances_applies_once(env, fixtures_present):
    store, clock, svc = env
    iid, p = ready_to_execute(svc)
    api1, api2 = bootstrap.build(store, clock, POLICY), bootstrap.build(store, clock, POLICY)
    barrier, results = threading.Barrier(2), []

    def hit(s):
        barrier.wait()
        results.append(execute(s, iid, p, key="K-race"))

    threads = [threading.Thread(target=hit, args=(s,)) for s in (api1, api2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(r.status_code for r in results) == [200, 202]
    assert len(store.data["outbox"]) == 1
    t = types(store, iid)
    assert t.count("action_accepted") == 1 and t.count("action_replayed") == 1  # one effect, two audit rows


def test_a_second_key_for_the_same_action_is_refused(env, fixtures_present):
    store, _, svc = env
    iid, p = ready_to_execute(svc)
    execute(svc, iid, p)
    assert err(execute, svc, iid, p, key="K-2").code in ("INVALID_TRANSITION", "POLICY_REFUSED")
    assert len(store.data["outbox"]) == 1


# ---- validation order (statement §12) ---------------------------------------------------------------------------


def test_validation_order(env, fixtures_present):
    _, _, svc = env
    assert (
        err(
            svc.commands.dispatch,
            {"type": "execute", "incident_id": "INC-nope", "plan_id": "p", "action_id": "a", "idempotency_key": "k"},
            MGR,
        ).code
        == "NOT_FOUND"
    )
    iid, p = ready_to_execute(svc)
    assert (
        err(
            svc.commands.dispatch,
            {"type": "execute", "incident_id": iid, "plan_id": 7, "action_id": "a", "idempotency_key": "k"},
            SRE,
        ).code
        == "VALIDATION_ERROR"
    )
    assert (
        err(
            svc.commands.dispatch,
            {"type": "execute", "incident_id": iid, "plan_id": "nope", "action_id": "a", "idempotency_key": "k"},
            MGR,
        ).code
        == "NOT_FOUND"
    )  # 2 before 4
    first = execute(svc, iid, p, key="K-ord")
    replay = execute(svc, iid, p, key="K-ord", actor=MGR)  # 3 before 4: the key is checked before the role
    assert replay.status_code == 200 and replay.body["original"] == first.body
    assert err(execute, svc, iid, p, key="K-new", actor=MGR).code == "FORBIDDEN_ROLE"


# ---- the safety chain through commands (R4) ---------------------------------------------------------------------


def test_corrected_f_is_held_with_both_reasons(env, fixtures_present):
    _, _, svc = env
    iid = attributed(svc, "corrected/F", "f3e8d21")
    p = plan(svc, iid)
    req = svc.queries.incident(iid)["approval_request"]
    assert p["status"] == "AWAITING_APPROVAL" and len(req["reasons"]) >= 2
    e = err(execute, svc, iid, p)
    assert e.code == "APPROVAL_MISSING" and "emergency" in e.detail and "human_recency" in e.detail


def test_corrected_g_refuses_out_of_band_and_allows_the_git_pr_path(env, fixtures_present):
    store, _, svc = env
    iid = attributed(svc, "corrected/G", "a41f9c2")
    p = plan(svc, iid)
    assert (p["combined"], p["status"], p["offers"]) == ("REFUSED", "PLANNING", ["open_revert_pr"])
    assert "guard_rejected" in types(store, iid)
    e = err(execute, svc, iid, p)
    assert e.code == "CONTROLLER_CONFLICT" and "argocd" in e.detail and "open_revert_pr" in e.detail
    pr = plan(svc, iid, rung="open_revert_pr")
    assert pr["combined"] == "ALLOWED"
    assert execute(svc, iid, pr, key="K-pr").status_code == 202


def test_new_human_change_after_approval_is_a_recent_human_change(env, fixtures_present):
    _, clock, svc = env
    iid, p = ready_to_execute(svc)  # approved at decision time 02:05
    clock.advance(minutes=2)
    later = ff.compact_cause("corrected/A", "a41f9c2")["changes"][0] | {
        "commit": "e9e9e9e",
        "committed_at": "2026-12-03T02:06:00+06:00",
        "principal": "late.editor@kolapata.example",
    }
    svc.commands.dispatch({"type": "observe_change", "incident_id": iid, "change": later}, SYS)
    e = err(execute, svc, iid, p)
    assert e.code == "RECENT_HUMAN_CHANGE" and "late.editor" in e.message + e.detail


def test_recent_change_on_a_plan_that_needed_no_approval(env, fixtures_present):
    _, _, svc = env
    iid = attributed(svc, "corrected/G", "a41f9c2")
    pr = plan(svc, iid, rung="open_revert_pr")
    assert pr["combined"] == "ALLOWED"
    change = ff.compact_cause("corrected/G", "a41f9c2")["changes"][0] | {
        "commit": "f00d",
        "committed_at": "2026-12-03T02:04:00+06:00",
    }
    svc.commands.dispatch({"type": "observe_change", "incident_id": iid, "change": change}, SYS)
    assert err(execute, svc, iid, pr).code == "RECENT_HUMAN_CHANGE"


def test_plan_edit_invalidates_the_earlier_approval(env, fixtures_present):
    _, _, svc = env
    iid, p = ready_to_execute(svc)
    action_id = p["guard_results"][0]["action_id"]
    edited = svc.commands.dispatch(
        {
            "type": "propose_plan",
            "incident_id": iid,
            "base_plan_id": p["plan_id"],
            "edits": [
                {
                    "action_id": action_id,
                    "changes": [{"path": "trafficPolicy.connectionPool.tcp.maxConnections", "desired": "150"}],
                }
            ],
        },
        PLAT,
    ).body
    assert edited["digest"] != p["digest"] and edited["status"] == "AWAITING_APPROVAL"
    assert err(execute, svc, iid, p).code == "PLAN_SUPERSEDED"
    assert err(execute, svc, iid, edited).code == "APPROVAL_MISSING"
    assert err(approve, svc, iid, p).code == "PLAN_SUPERSEDED"
    assert (
        err(
            svc.commands.dispatch,
            {"type": "propose_plan", "incident_id": iid, "base_plan_id": p["plan_id"], "edits": []},
            PLAT,
        ).code
        == "PLAN_SUPERSEDED"
    )
    assert (
        err(
            svc.commands.dispatch,
            {"type": "propose_plan", "incident_id": iid, "base_plan_id": edited["plan_id"], "edits": []},
            AGENT,
        ).code
        == "FORBIDDEN_ROLE"
    )
    approve(svc, iid, edited)
    assert execute(svc, iid, edited).status_code == 202


def test_unanswered_approval_escalates_and_is_never_auto_approved(env, fixtures_present):
    store, clock, svc = env
    iid = attributed(svc)
    p = plan(svc, iid)
    clock.advance(minutes=POLICY.approval_timeout_minutes - 1)
    assert svc.commands.expire_if_due(iid) is False
    clock.advance(minutes=1)
    e = err(approve, svc, iid, p)  # any command first sweeps the expired request
    assert e.code == "INVALID_TRANSITION"
    t = types(store, iid)
    assert t[-3:-1] == ["approval_expired", "incident_escalated"] and "approval_granted" not in t
    assert svc.queries.incident(iid)["status"] == "ESCALATED"


def test_kill_switch_refuses_execution_until_turned_off(env, fixtures_present):
    store, _, svc = env
    iid, p = ready_to_execute(svc)
    assert (
        err(svc.commands.dispatch, {"type": "set_kill_switch", "on": True, "rationale": "x"}, AGENT).code
        == "FORBIDDEN_ROLE"
    )
    svc.commands.dispatch({"type": "set_kill_switch", "on": True, "rationale": "drill"}, SRE)
    e = err(execute, svc, iid, p)
    assert e.code == "POLICY_REFUSED" and "kill switch" in e.message
    svc.commands.dispatch({"type": "set_kill_switch", "on": False, "rationale": "drill over"}, SRE)
    assert execute(svc, iid, p).status_code == 202
    assert [x["type"] for x in store.events("control:global")] == ["kill_switch_changed"] * 2


def test_control_flags_are_versioned(env):
    _, _, svc = env
    r = svc.commands.dispatch({"type": "set_control_flag", "flag": "agent_runaway", "value": True}, PLAT)
    assert r.body["version"] == 1
    assert (
        err(svc.commands.dispatch, {"type": "set_control_flag", "flag": "rm_rf", "value": 1}, PLAT).code
        == "VALIDATION_ERROR"
    )


def test_hourly_action_quota(env, fixtures_present):
    _, _, svc = env
    for i in range(POLICY.max_actions_per_hour):
        iid, p = ready_to_execute(svc)
        assert execute(svc, iid, p, key=f"K-{i}").status_code == 202
    iid, p = ready_to_execute(svc)
    e = err(execute, svc, iid, p, key="K-over")
    assert e.code == "POLICY_REFUSED" and "quota" in e.message


# ---- the agent's limits (D21) -------------------------------------------------------------------------------------


def storm(svc):
    c = ff.compact_cause("corrected/A", "a41f9c2", mechanism="retry_storm")
    return attributed(svc, cand=c)


def test_agent_never_approves_raises_autonomy_or_executes_l2(env, fixtures_present):
    _, _, svc = env
    iid = attributed(svc)
    p = plan(svc, iid)
    assert err(approve, svc, iid, p, actor=AGENT).code == "FORBIDDEN_ROLE"
    assert (
        err(svc.commands.dispatch, {"type": "set_autonomy", "incident_id": iid, "level": "L3"}, AGENT).code
        == "FORBIDDEN_ROLE"
    )
    assert err(execute, svc, iid, p, actor=AGENT).code == "FORBIDDEN_ROLE"


def test_agent_runs_an_l3_action_only_at_l3_and_not_after_takeover(env, fixtures_present):
    _, clock, svc = env
    iid = storm(svc)
    p = plan(svc, iid)
    assert err(execute, svc, iid, p, actor=AGENT).code == "FORBIDDEN_ROLE"  # incident runs at L1
    svc.commands.dispatch({"type": "set_autonomy", "incident_id": iid, "level": "L3", "reason": "drill"}, SRE)
    p = plan(svc, iid)
    svc.commands.dispatch({"type": "takeover", "incident_id": iid, "reason": "human drives"}, SRE)
    assert err(execute, svc, iid, p, actor=AGENT).code == "FORBIDDEN_ROLE"

    iid2 = storm(svc)
    clock.advance(minutes=21)  # the incident's decision clock passes 02:25: the 01:55 change is outside recency
    svc.commands.dispatch({"type": "set_autonomy", "incident_id": iid2, "level": "L3"}, SRE)
    p2 = plan(svc, iid2)
    assert p2["combined"] == "ALLOWED"
    assert execute(svc, iid2, p2, actor=AGENT).status_code == 202


def test_autonomy_cap_comes_from_policy(env, fixtures_present):
    store, clock, _ = env
    svc = bootstrap.build(store, clock, replace(POLICY, max_operator_autonomy="L2"))
    iid = attributed(svc)
    assert (
        err(svc.commands.dispatch, {"type": "set_autonomy", "incident_id": iid, "level": "L3"}, SRE).code
        == "POLICY_REFUSED"
    )


# ---- execution results, verification and closure (R5/R6) -------------------------------------------------------


def test_failed_effect_escalates_and_a_human_can_resume(env, fixtures_present):
    _, _, svc = env
    iid, p = ready_to_execute(svc)
    execute(svc, iid, p)
    receipt(svc, iid, p, outcome="failed")
    assert svc.queries.incident(iid)["status"] == "ESCALATED"
    assert err(receipt, svc, iid, p).code == "INVALID_TRANSITION"  # a receipt is recorded once
    svc.commands.dispatch({"type": "resume", "incident_id": iid, "reason": "new plan"}, SRE)
    doc = svc.queries.incident(iid)
    assert (
        doc["status"] == "PLANNING"
        and doc["escalation"]["reason"] == f"action {p['guard_results'][0]['action_id']} failed"
    )


def test_failed_verification_replans_then_escalates_without_looping(env, fixtures_present):
    _, _, svc = env
    iid, p = ready_to_execute(svc)
    execute(svc, iid, p)
    receipt(svc, iid, p)
    for n in range(POLICY.max_replans):
        assert verify(svc, iid, cause=True, symptom=False).body["status"] == "PLANNING"
        p = plan(svc, iid)
        approve(svc, iid, p)
        execute(svc, iid, p, key=f"K-re-{n}")
        receipt(svc, iid, p)
    assert verify(svc, iid, cause=True, symptom=False).body["status"] == "ESCALATED"


def test_unknown_facts_keep_verifying_and_void_an_earlier_verification(env, fixtures_present):
    store, _, svc = env
    iid, p = ready_to_execute(svc)
    execute(svc, iid, p)
    receipt(svc, iid, p)
    verify(svc, iid)
    verify(svc, iid, hold=None)  # new data arrives before closure and the hold is no longer known
    assert svc.queries.incident(iid)["status"] == "VERIFYING"
    assert "verification_pending" in types(store, iid)
    assert (
        err(svc.commands.dispatch, {"type": "close", "incident_id": iid, "rationale": "x"}, SRE).code
        == "VERIFICATION_REQUIRED"
    )


def test_human_returns_to_planning_from_verifying(env, fixtures_present):
    _, _, svc = env
    iid, p = ready_to_execute(svc)
    execute(svc, iid, p)
    receipt(svc, iid, p)
    r = svc.commands.dispatch({"type": "return_to_planning", "incident_id": iid, "reason": "symptom back"}, SRE)
    assert r.body["status"] == "PLANNING"


def test_reopen_keeps_the_original_closure_and_recurrence_links(env, fixtures_present):
    _, _, svc = env
    iid, p = ready_to_execute(svc)
    execute(svc, iid, p)
    receipt(svc, iid, p)
    verify(svc, iid)
    svc.commands.dispatch({"type": "close", "incident_id": iid, "rationale": "held"}, SRE)
    svc.commands.dispatch({"type": "reopen", "incident_id": iid, "reason": "regressed"}, SRE)
    doc = svc.queries.incident(iid)
    assert doc["status"] == "ATTRIBUTING" and len(doc["closures"]) == 1 and doc["closure"] is None
    new = svc.commands.dispatch(ff.open_command(ff.compact_doc("corrected/A"), recurrence_of=iid), SYS)
    new_id = new.body["incident_id"]
    assert svc.queries.incident(iid)["recurrences"] == [new_id]
    assert svc.queries.incident(new_id)["recurrence_of"] == iid
    assert (
        err(svc.commands.dispatch, ff.open_command(ff.compact_doc("corrected/A"), recurrence_of="INC-x"), SYS).code
        == "NOT_FOUND"
    )


# ---- attribution review (R2 confirm) ------------------------------------------------------------------------------


def proposed(svc, cand=None):
    iid = svc.commands.dispatch(ff.open_command(ff.compact_doc("corrected/A")), SYS).body["incident_id"]
    c = cand or ff.compact_cause("corrected/A", "a41f9c2")
    svc.commands.dispatch(
        {"type": "propose_attribution", "incident_id": iid, "decision": "propose", "candidates": [c]}, AGENT
    )
    return iid, c


def test_confirm_needs_evidence_and_a_ruled_out_alternative(env, fixtures_present):
    _, _, svc = env
    c = ff.compact_cause("corrected/A", "a41f9c2", ruled_out=())
    iid, _ = proposed(svc, c)
    assert (
        err(
            svc.commands.dispatch,
            {"type": "review_attribution", "incident_id": iid, "decision": "confirm", "candidate_id": "C1"},
            SRE,
        ).code
        == "VALIDATION_ERROR"
    )
    assert (
        err(
            svc.commands.dispatch,
            {"type": "review_attribution", "incident_id": iid, "decision": "confirm", "candidate_id": "C9"},
            SRE,
        ).code
        == "NOT_FOUND"
    )


def test_correction_is_stored_with_its_key_and_prior_attribution(env, fixtures_present):
    store, _, svc = env
    iid, c = proposed(svc)
    fixed = c | {"candidate_id": "C2", "mechanism": "host_ejection"}
    r = svc.commands.dispatch(
        {
            "type": "review_attribution",
            "incident_id": iid,
            "decision": "correct",
            "candidate": fixed,
            "rationale": "UH flags, not UO",
        },
        PLAT,
    )
    corr = store.data["corrections"][0]
    assert corr["id"] == r.body["correction_id"] and corr["before"]["candidate_id"] == "C1"
    assert corr["key"]["mechanism"] == "host_ejection"
    assert corr["key"]["field_path"] == "trafficPolicy.connectionPool.tcp.maxConnections"
    doc = svc.queries.incident(iid)
    assert doc["status"] == "ATTRIBUTED" and doc["attribution"]["proposals"][0]["candidates"][0] == c


def test_decline_then_correct_from_review(env, fixtures_present):
    _, _, svc = env
    iid, c = proposed(svc)
    svc.commands.dispatch(
        {
            "type": "review_attribution",
            "incident_id": iid,
            "decision": "decline",
            "rationale": "trace evidence missing",
            "missing": ["server span"],
        },
        SRE,
    )
    assert svc.queries.incident(iid)["status"] == "NEEDS_REVIEW"
    svc.commands.dispatch(
        {
            "type": "review_attribution",
            "incident_id": iid,
            "decision": "correct",
            "candidate": c,
            "rationale": "span found",
        },
        SRE,
    )
    assert svc.queries.incident(iid)["status"] == "ATTRIBUTED"


def test_owner_reviews_only_their_own_service(env, fixtures_present):
    _, _, svc = env
    iid, _ = proposed(svc)
    assert (
        err(
            svc.commands.dispatch,
            {"type": "review_attribution", "incident_id": iid, "decision": "confirm", "candidate_id": "C1"},
            OWNER,
        ).code
        == "FORBIDDEN_ROLE"
    )
    svc.commands.dispatch(
        {"type": "review_attribution", "incident_id": iid, "decision": "confirm", "candidate_id": "C1"},
        Actor("owner.pay", "owner", "payments-api"),
    )


def test_agent_declines_with_a_missing_list(env, fixtures_present):
    _, _, svc = env
    iid = svc.commands.dispatch(ff.open_command(ff.compact_doc("corrected/A")), SYS).body["incident_id"]
    svc.commands.dispatch(
        {
            "type": "propose_attribution",
            "incident_id": iid,
            "decision": "decline",
            "reason": "insufficient evidence",
            "missing": ["traces", "git history"],
        },
        AGENT,
    )
    doc = svc.queries.incident(iid)
    assert doc["status"] == "NEEDS_REVIEW" and doc["attribution"]["declined"]["missing"] == ["traces", "git history"]


# ---- invalid transitions and inputs ------------------------------------------------------------------------------


def test_invalid_transitions_are_refused_with_the_current_status(env, fixtures_present):
    _, _, svc = env
    iid = svc.commands.dispatch(ff.open_command(ff.compact_doc("corrected/A")), SYS).body["incident_id"]
    e = err(svc.commands.dispatch, {"type": "propose_plan", "incident_id": iid}, SRE)
    assert e.code == "INVALID_TRANSITION" and "DETECTED" in e.detail
    assert (
        err(svc.commands.dispatch, {"type": "resume", "incident_id": iid, "reason": "x"}, SRE).code
        == "INVALID_TRANSITION"
    )
    assert (
        err(svc.commands.dispatch, {"type": "close", "incident_id": iid, "rationale": "x"}, SRE).code
        == "VERIFICATION_REQUIRED"
    )


def test_bad_inputs_are_validation_errors(env, fixtures_present):
    _, _, svc = env
    iid = attributed(svc)
    for cmd in (
        {"type": "change_severity", "incident_id": iid, "severity": "SEV-9", "reason": "x"},
        {"type": "propose_plan", "incident_id": iid, "rung": "delete_namespace"},
        {"type": "set_autonomy", "incident_id": iid, "level": "L7"},
        {"type": "teleport", "incident_id": iid},
        {"type": "approve", "incident_id": iid, "plan_digest": 5},
    ):
        assert err(svc.commands.dispatch, cmd, SRE).code == "VALIDATION_ERROR", cmd
    assert (
        err(svc.commands.dispatch, {"type": "open_incident", "service": "payments-api"}, SYS).code == "VALIDATION_ERROR"
    )  # no decision time and no window end


def test_open_incident_twice_with_the_same_id_is_refused(env, fixtures_present):
    _, _, svc = env
    cmd = ff.open_command(ff.compact_doc("corrected/A"), incident_id="INC-fixed")
    svc.commands.dispatch(cmd, SYS)
    assert err(svc.commands.dispatch, cmd, SYS).code == "INVALID_TRANSITION"
    assert err(svc.commands.dispatch, ff.open_command(ff.compact_doc("corrected/A")), SRE).code == "FORBIDDEN_ROLE"


def test_severity_change_is_recorded_as_a_human_decision(env, fixtures_present):
    _, _, svc = env
    iid = attributed(svc)
    svc.commands.dispatch(
        {"type": "change_severity", "incident_id": iid, "severity": "SEV-2", "reason": "canary only"}, SRE
    )
    doc = svc.queries.incident(iid)
    assert doc["severity"] == "SEV-2" and doc["human_decisions"][-1]["type"] == "severity_changed"


def test_decision_clock_is_the_replay_clock_not_the_wall_clock(env, fixtures_present):
    store, _, svc = env
    iid = attributed(svc)
    first = store.events(f"incident:{iid}")[0]
    assert first["occurred_at"] == "2026-12-03T02:05:00+06:00"
