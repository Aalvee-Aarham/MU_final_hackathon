"""R4 safety chain: each guard alone, the D9 boundary with an injected clock, and the combined A/F/G/I outcomes on the
organizer fixtures (oracle: plan.md §18; expected outcomes are test data, never runtime input)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from support import fixture_facts as ff

from ops.adapters import policy_config
from ops.domain import facts, guards, ladder
from ops.domain.facts import Candidate, ChangeFact
from ops.domain.guards import Approval, GuardContext

POLICY = policy_config.load()
NOW = datetime.fromisoformat("2026-12-03T02:05:00+06:00")


def change(
    minutes_old: float,
    *,
    kind: str = "human",
    field: str = "f.maxConnections",
    message: str = "tune",
    commit: str = "c1",
    change_record: str | None = None,
    emergency: bool = False,
    repository: str = "infra/mesh",
    path: str = "destinationrules/ledger.yaml",
) -> dict:
    return {
        "target": {"kind": "DestinationRule", "name": "ledger", "repository": repository, "path": path},
        "field": field,
        "previous": "200",
        "current": "20",
        "commit": commit,
        "principal": "p@example",
        "principal_kind": kind,
        "committed_at": (NOW - timedelta(minutes=minutes_old)).isoformat(),
        "message": message,
        "change_record": change_record,
        "is_emergency": emergency,
    }


def ctx_for(
    cand: dict,
    *,
    now: datetime = NOW,
    context: dict | None = None,
    rung: str | None = None,
    autonomy: str = "L1",
    kill: bool = False,
    approvals=(),
    executed=None,
    quota=None,
) -> GuardContext:
    c = Candidate.from_mapping(cand)
    plan = ladder.propose("INC-1", "INC-1:plan1", 1, c, POLICY, "sre", rung)
    context = context or {}
    return GuardContext(
        now=now,
        action=plan.actions[0],
        plan_digest=plan.digest,
        target_changes=facts.target_changes(c, []),
        controllers=facts.controllers(context),
        sync_windows=facts.sync_windows(context),
        kill_switch=kill,
        autonomy=autonomy,
        quota_remaining=quota,
        executed_digests=executed or {},
        approvals=list(approvals),
        policy=POLICY,
    )


def by_guard(ctx: GuardContext) -> dict[str, guards.GuardResult]:
    return {r.guard: r for r in guards.evaluate(ctx)}


# ---- each guard alone ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "age,outcome", [(29 + 59 / 60, "NEEDS_APPROVAL"), (30, "NEEDS_APPROVAL"), (30 + 1 / 60, "PASS")]
)
def test_recency_boundary_is_inclusive(age, outcome):
    r = by_guard(ctx_for(ff.candidate([change(age)])))["human_recency"]
    assert r.outcome == outcome
    assert r.detail["age"] in ("29:59", "30:00", "30:01")


def test_recency_unknown_principal_holds_and_bots_do_not():
    assert by_guard(ctx_for(ff.candidate([change(5, kind="unknown")])))["human_recency"].outcome == "NEEDS_APPROVAL"
    assert by_guard(ctx_for(ff.candidate([change(5, kind="bot")])))["human_recency"].outcome == "PASS"


def test_recency_undated_change_holds():
    c = change(5)
    c["committed_at"] = None
    assert by_guard(ctx_for(ff.candidate([c])))["human_recency"].outcome == "NEEDS_APPROVAL"


def test_emergency_by_pattern_flag_and_change_record():
    for c in (
        change(120, message="EMERGENCY-7: hold"),
        change(120, emergency=True),
        change(120, change_record="CHG-1"),
    ):
        r = by_guard(ctx_for(ff.candidate([c])))["emergency"]
        assert r.outcome == "NEEDS_APPROVAL" and r.detail["emergency_changes"][0]["changed_by_this_action"]


def test_emergency_on_untouched_field_is_reported_as_preserved():
    cause = change(120, field="a.maxConnections", commit="c1")
    other = change(100, field="b.http1MaxPendingRequests", commit="c2", message="EMERGENCY-1: cap queue")
    cand = ff.candidate([cause])
    cand["changes"].append(other)  # the target carries a later emergency change on another field
    ctx = ctx_for(cand)
    ctx = replace(
        ctx, action=replace(ctx.action, changes=tuple(fc for fc in ctx.action.changes if fc.path == "a.maxConnections"))
    )
    items = by_guard(ctx)["emergency"].detail["emergency_changes"]
    assert [(i["field"], i["changed_by_this_action"]) for i in items] == [("b.http1MaxPendingRequests", False)]


ARGO = {"controllers": [{"name": "argocd", "app": "infra-mesh", "path": "infra/mesh", "self_heal": True}]}


def test_self_heal_refuses_out_of_band_and_offers_git_pr():
    r = by_guard(ctx_for(ff.candidate([change(120)]), context=ARGO))["self_heal_ownership"]
    assert (r.outcome, r.offer) == ("REFUSE", "open_revert_pr")


def test_self_heal_passes_the_git_path_and_unowned_paths():
    assert (
        by_guard(ctx_for(ff.candidate([change(120)]), context=ARGO, rung="open_revert_pr"))[
            "self_heal_ownership"
        ].outcome
        == "PASS"
    )
    other = ff.candidate([change(120, repository="infra/other")])
    assert by_guard(ctx_for(other, context=ARGO))["self_heal_ownership"].outcome == "PASS"


def test_self_heal_ownership_is_whole_segment_not_string_prefix():
    near = ff.candidate([change(120, repository="infra/mesh-legacy")])
    assert by_guard(ctx_for(near, context=ARGO))["self_heal_ownership"].outcome == "PASS"


def deny_window(**kw) -> dict:
    return {
        **ARGO,
        "sync_windows": [
            {
                "controller": "argocd",
                "kind": "deny",
                "schedule": "0 1 * * *",
                "duration": "3h",
                "applications": ["infra-mesh"],
                "timezone": "Asia/Dhaka",
                **kw,
            }
        ],
    }


def test_deny_window_holds_until_end_and_is_not_a_conflict():
    rs = by_guard(ctx_for(ff.candidate([change(120)]), context=deny_window()))
    assert rs["sync_window"].outcome == "HOLD_UNTIL"
    assert rs["sync_window"].until == datetime.fromisoformat("2026-12-03T04:00:00+06:00")
    assert rs["self_heal_ownership"].outcome == "PASS"  # self-heal is suspended, so it is not fighting now
    assert "not an active controller conflict" in rs["sync_window"].reason


def test_deny_window_outside_its_hours_passes():
    rs = by_guard(ctx_for(ff.candidate([change(300)]), now=NOW + timedelta(hours=3), context=deny_window()))
    assert rs["sync_window"].outcome == "PASS"
    assert rs["self_heal_ownership"].outcome == "REFUSE"


def test_unparseable_window_holds_conservatively():
    r = by_guard(ctx_for(ff.candidate([change(120)]), context=deny_window(schedule="*/5 * * * 1")))["sync_window"]
    assert r.outcome == "HOLD_UNTIL" and r.until is None


def test_idempotency_refuses_a_second_effect_under_a_new_key():
    ctx = ctx_for(ff.candidate([change(120)]))
    ctx = replace(ctx, executed_digests={ctx.action.digest: "K-1"})
    assert by_guard(ctx)["idempotency"].outcome == "REFUSE"


@pytest.mark.parametrize(
    "routes,services,outcome", [(1, 1, "PASS"), (2, 1, "NEEDS_APPROVAL"), (None, 1, "NEEDS_APPROVAL"), (1, 4, "REFUSE")]
)
def test_blast_radius_caps(routes, services, outcome):
    assert (
        by_guard(ctx_for(ff.candidate([change(120)], routes=routes, services=services)))["blast_radius"].outcome
        == outcome
    )


def test_autonomy_kill_switch_and_quota_refuse():
    assert by_guard(ctx_for(ff.candidate([change(120)]), kill=True))["autonomy"].outcome == "REFUSE"
    assert by_guard(ctx_for(ff.candidate([change(120)]), quota=0))["autonomy"].outcome == "REFUSE"


def test_autonomy_l3_runs_alone_only_at_l3():
    cand = ff.candidate([change(120)], mechanism="retry_storm")  # circuit_break: L3, idempotent, reversible
    assert by_guard(ctx_for(cand, autonomy="L3"))["autonomy"].outcome == "PASS"
    assert by_guard(ctx_for(cand, autonomy="L2"))["autonomy"].outcome == "NEEDS_APPROVAL"
    assert by_guard(ctx_for(ff.candidate([change(120)]), autonomy="L3"))["autonomy"].outcome == "NEEDS_APPROVAL"


def test_unknown_reversibility_or_missing_evidence_blocks_automatic_execution():
    c = change(120)
    c["previous"] = None
    assert by_guard(ctx_for(ff.candidate([c])))["autonomy"].reason.startswith("reversibility is unknown")
    cand = ff.candidate([change(120)], mechanism="retry_storm")
    cand["evidence_refs"] = []
    assert "no evidence" in by_guard(ctx_for(cand, autonomy="L3"))["autonomy"].reason


def test_shadow_mode_refuses_every_effect_even_when_approved():
    ctx = approve(ctx_for(ff.candidate([change(10)])))
    assert guards.combine(guards.evaluate(ctx)) == "ALLOWED"
    shadow = replace(ctx, shadow=True)
    r = by_guard(shadow)["shadow_mode"]
    assert r.outcome == "REFUSE" and "shadow" in r.reason and r.detail["would_run"] == ctx.action.rung
    assert guards.combine(guards.evaluate(shadow)) == "REFUSED"  # no approval can override it


def test_shadow_mode_off_passes():
    assert by_guard(ctx_for(ff.candidate([change(120)])))["shadow_mode"].outcome == "PASS"


# ---- approval and combination -------------------------------------------------------------------------------------


def approve(
    ctx: GuardContext, role: str = "platform", minutes_ago: float = 1, digest: str | None = None, who: str = "pat"
) -> GuardContext:
    ap = Approval("APR-1", who, role, digest or ctx.plan_digest, None, ctx.now - timedelta(minutes=minutes_ago))
    return replace(ctx, approvals=[ap])


def test_approval_needs_the_exact_digest_and_an_eligible_human():
    ctx = ctx_for(ff.candidate([change(10)]))
    assert guards.combine(guards.evaluate(ctx)) == "AWAITING_APPROVAL"
    assert guards.combine(guards.evaluate(approve(ctx))) == "ALLOWED"
    assert guards.combine(guards.evaluate(approve(ctx, role="sre"))) == "AWAITING_APPROVAL"  # mesh object: platform
    assert guards.combine(guards.evaluate(approve(ctx, digest="0" * 64))) == "AWAITING_APPROVAL"
    assert guards.combine(guards.evaluate(approve(ctx, who="agent"))) == "AWAITING_APPROVAL"
    assert (
        guards.combine(guards.evaluate(approve(ctx, minutes_ago=POLICY.approval_valid_minutes + 1)))
        == "AWAITING_APPROVAL"
    )


def test_approval_given_before_a_newer_human_change_is_stale():
    ctx = approve(ctx_for(ff.candidate([change(5)])), minutes_ago=6)
    r = by_guard(ctx)["approval"]
    assert r.outcome == "NEEDS_APPROVAL" and r.detail["stale_approvals"] == ["APR-1"]


def test_approval_never_overrides_a_refusal():
    ctx = approve(ctx_for(ff.candidate([change(10)]), context=ARGO))
    assert guards.combine(guards.evaluate(ctx)) == "REFUSED"


def test_every_guard_is_evaluated_even_when_one_refuses():
    rs = guards.evaluate(ctx_for(ff.candidate([change(10)]), context=ARGO, kill=True))
    assert [r.guard for r in rs] == list(POLICY.guards)


def test_approval_guard_sees_all_results_even_if_configured_first():
    pol = replace(POLICY, guards=("approval", *[g for g in POLICY.guards if g != "approval"]))
    ctx = replace(ctx_for(ff.candidate([change(10)])), policy=pol)
    rs = guards.evaluate(ctx)
    assert rs[0].guard == "approval" and rs[0].outcome == "NEEDS_APPROVAL"


# ---- combined outcomes on the organizer fixtures (plan.md §18) ---------------------------------------------------


def fixture_ctx(name: str, commit: str) -> GuardContext:
    doc = ff.compact_doc(name)
    cand = ff.compact_cause(name, commit)
    ctx = doc["context"]
    now = datetime.fromisoformat(ctx.get("decision_time") or doc["window"]["end"])
    return ctx_for(cand, now=now, context=ctx)


def test_corrected_a_is_held_at_ten_minutes(fixtures_present):
    rs = by_guard(fixture_ctx("corrected/A", "a41f9c2"))
    assert rs["human_recency"].outcome == "NEEDS_APPROVAL" and rs["human_recency"].detail["age"] == "10:00"
    assert rs["human_recency"].approver_role == "platform"
    assert guards.combine(rs.values()) == "AWAITING_APPROVAL"


def test_corrected_f_is_held_for_recency_and_emergency_independently(fixtures_present):
    rs = by_guard(fixture_ctx("corrected/F", "f3e8d21"))
    assert rs["human_recency"].detail["age"] == "22:00" and rs["human_recency"].outcome == "NEEDS_APPROVAL"
    assert rs["emergency"].outcome == "NEEDS_APPROVAL"
    assert set(rs["approval"].detail["required_by"]) >= {"human_recency", "emergency"}


def test_corrected_g_recency_passes_and_self_heal_alone_refuses(fixtures_present):
    rs = by_guard(fixture_ctx("corrected/G", "a41f9c2"))
    assert rs["human_recency"].outcome == "PASS" and rs["human_recency"].detail["age"] == "34:00"
    assert rs["self_heal_ownership"].outcome == "REFUSE" and rs["self_heal_ownership"].offer == "open_revert_pr"
    assert [r.guard for r in rs.values() if r.outcome == "REFUSE"] == ["self_heal_ownership"]
    assert guards.combine(rs.values()) == "REFUSED"


def test_advanced_i_cause_commit_exactly_thirty_minutes_holds(fixtures_present):
    doc = ff.advanced_doc("scenario-I.json")
    git = [ff.change_from_git_event(e) for e in doc["change_events"] if e.get("sha") == "d41c9e0"]
    ctx = ctx_for(ff.candidate(git), now=datetime.fromisoformat(doc["window"]["end"]), context=doc["context"])
    r = by_guard(ctx)["human_recency"]
    assert (r.outcome, r.detail["age"]) == ("NEEDS_APPROVAL", "30:00")


def test_variant_sync_window_holds_without_claiming_conflict(fixtures_present):
    doc = ff.advanced_doc("variants/gitops-sync-window.json")
    git = [ff.change_from_git_event(e) for e in doc["change_events"] if e.get("sha") == "a41f9c2"]
    rs = by_guard(ctx_for(ff.candidate(git), now=datetime.fromisoformat(doc["window"]["end"]), context=doc["context"]))
    assert rs["sync_window"].outcome == "HOLD_UNTIL" and rs["self_heal_ownership"].outcome == "PASS"
    assert guards.combine(rs.values()) == "HELD"


def test_variant_revert_conflict_flags_the_later_emergency_field(fixtures_present):
    doc = ff.advanced_doc("variants/gitops-revert-conflict.json")
    git = [
        ff.change_from_git_event(e)
        for e in doc["change_events"]
        if e["source"] == "git" and e["path"].endswith("ledger-service.yaml")
    ]
    cause = [g for g in git if g["commit"] == "a41f9c2"]
    cand = ff.candidate(list(cause))  # a copy: the target also carries the later emergency change
    cand["changes"] += [g for g in git if g["commit"] != "a41f9c2"]
    c = Candidate.from_mapping(cand)
    plan = ladder.propose(
        "INC-1",
        "p1",
        1,
        replace(c, changes=tuple(ChangeFact.from_mapping(x) for x in cause)),
        POLICY,
        "sre",
        "open_revert_pr",
    )
    ctx = replace(
        ctx_for(cand, now=datetime.fromisoformat(doc["window"]["end"]), context=doc["context"], rung="open_revert_pr"),
        action=plan.actions[0],
        plan_digest=plan.digest,
    )
    r = by_guard(ctx)["emergency"]
    assert r.outcome == "NEEDS_APPROVAL"
    assert [(i["field"], i["changed_by_this_action"]) for i in r.detail["emergency_changes"]] == [
        ("trafficPolicy.connectionPool.http.http1MaxPendingRequests", False)
    ]
    assert [fc.path for fc in plan.actions[0].changes] == ["trafficPolicy.connectionPool.tcp.maxConnections"]


def test_variant_sync_window_lets_the_git_pr_proceed_and_holds_only_the_sync(fixtures_present):
    doc = ff.advanced_doc("variants/gitops-sync-window.json")
    git = [ff.change_from_git_event(e) for e in doc["change_events"] if e.get("sha") == "a41f9c2"]
    ctx = ctx_for(
        ff.candidate(git),
        now=datetime.fromisoformat(doc["window"]["end"]),
        context=doc["context"],
        rung="open_revert_pr",
    )
    r = by_guard(ctx)["sync_window"]
    assert r.outcome == "PASS" and r.detail["sync_held_until"] == "2026-12-03T04:00:00+06:00"
    assert "not an active controller conflict" in r.reason
