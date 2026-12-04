"""Git-native remediation saga against a real local bare repository (R11, D15; stream 3B §8): field-level patch,
deterministic branch, PR record, platform review of the exact diff digest, simulated CI, merge without force, simulated
controller sync, verification; compensations in reverse on rejection, timeout or kill switch."""

from __future__ import annotations

import pytest
from support import fixture_facts as ff
from support import worker_env as we

from ops.adapters.remediation.gitpr import GitRepo
from ops.adapters.remediation.plant import model
from ops.domain.errors import DomainError

PENDING = model.MAX_PENDING


@pytest.fixture
def env(tmp_path):
    return we.make(tmp_path)


def saga_of(env, iid):
    doc = env.doc(iid)
    action_id = list(doc["executions"])[-1]  # the latest execution
    return action_id, doc["sagas"].get(action_id)


def review(env, iid, decision="approve", actor=we.PLAT, digest=None):
    action_id, saga = saga_of(env, iid)
    return env.d(
        {
            "type": "review_pr",
            "incident_id": iid,
            "action_id": action_id,
            "decision": decision,
            "diff_digest": digest or saga["pr"]["diff_digest"],
            "rationale": "diff reviewed",
        },
        actor,
    )


def variant(name):
    doc = ff.advanced_doc(f"variants/{name}.json")
    git = [
        ff.change_from_git_event(e)
        for e in doc["change_events"]
        if e["source"] == "git" and e["path"].endswith("ledger-service.yaml")
    ]
    return doc, git


def test_corrected_g_out_of_band_refused_then_pr_path_merges_syncs_and_verifies(env, fixtures_present):
    iid = env.open("corrected/G", "a41f9c2")
    oob = env.d({"type": "propose_plan", "incident_id": iid}).body
    assert oob["combined"] == "REFUSED" and oob["offers"] == ["open_revert_pr"]
    env.plan_and_execute(iid, rung="open_revert_pr")
    env.worker().drain()
    action_id, saga = saga_of(env, iid)
    assert saga["status"] == "awaiting_review" and saga["pr"]["branch"].startswith(f"chabagan/{iid}/")
    assert (
        "-  maxConnections: 20" in saga["pr"]["diff"].replace("      ", "")
        or "maxConnections: 20" in saga["pr"]["diff"]
    )
    assert env.doc(iid)["status"] == "EXECUTING"  # nothing merged, nothing claimed yet
    with pytest.raises(DomainError) as e:
        review(env, iid, actor=we.SRE)
    assert e.value.code == "FORBIDDEN_ROLE"
    with pytest.raises(DomainError) as e:
        review(env, iid, actor=we.AGENT)
    assert e.value.code == "FORBIDDEN_ROLE"  # the model is never the reviewer
    with pytest.raises(DomainError) as e:
        review(env, iid, digest="0" * 64)
    assert e.value.code == "PLAN_SUPERSEDED"
    review(env, iid)
    env.worker().drain()
    doc = env.doc(iid)
    steps = [(s["step"], s["status"]) for s in doc["sagas"][action_id]["steps"]]
    assert steps == [
        ("patch", "ok"),
        ("branch", "ok"),
        ("pr_opened", "ok"),
        ("ci", "ok"),
        ("merge", "ok"),
        ("sync", "ok"),
    ]
    assert doc["status"] == "VERIFYING" and doc["verification"]["cause_removed"] is True
    repo = GitRepo(env.git_root)
    log = repo.log()
    assert log[0].endswith(f"(reviewed {doc['sagas'][action_id]['review']['diff_digest'][:12]} by platform.nadia)")
    assert any("hotfix" in line or "cap" in line for line in log)  # the original history is intact
    target = doc["attribution"]["confirmed"]["target"]
    assert repo.head_values(target, [model.MAX_CONNECTIONS])[model.MAX_CONNECTIONS] == "200"


def test_saga_steps_are_idempotent_on_resume(env, fixtures_present):
    iid = env.open("corrected/G", "a41f9c2")
    env.plan_and_execute(iid, rung="open_revert_pr")
    env.worker().drain()
    review(env, iid)
    env.worker().drain()
    repo = GitRepo(env.git_root)
    before = repo.log()
    _, saga = saga_of(env, iid)
    again = repo.merge(saga["pr"]["branch"], "again")
    assert again["already"] is True and repo.log() == before  # a resumed merge is reported, not repeated


def test_revert_conflict_preserves_the_later_emergency_change(env, fixtures_present):
    doc, git = variant("gitops-revert-conflict")
    cause = [g for g in git if g["commit"] == "a41f9c2"]
    later = [g for g in git if g["commit"] != "a41f9c2"]
    iid = env.open("corrected/G", "a41f9c2", context=doc["context"], changes=list(cause))
    for change in later:
        env.d({"type": "observe_change", "incident_id": iid, "change": change}, we.SYS)
    env.plan_and_execute(iid, rung="open_revert_pr")
    env.worker().drain()
    _, saga = saga_of(env, iid)
    patch = saga["steps"][0]["receipt"]
    assert list(patch["changed"]) == [model.MAX_CONNECTIONS]
    assert "spec.trafficPolicy.connectionPool.http.http1MaxPendingRequests" in patch["untouched"]
    review(env, iid)
    env.worker().drain()
    repo = GitRepo(env.git_root)
    target = env.doc(iid)["attribution"]["confirmed"]["target"]
    heads = repo.head_values(target, [model.MAX_CONNECTIONS, PENDING])
    assert heads == {model.MAX_CONNECTIONS: "200", PENDING: later[0]["current"]}  # CHG-2207 kept
    assert env.doc(iid)["status"] == "VERIFYING"


def test_ci_rejects_a_blanket_revert_that_would_erase_the_emergency_field(env, fixtures_present):
    _, git = variant("gitops-revert-conflict")
    repo = GitRepo(env.git_root)
    repo.seed(
        [
            {
                "path": g["target"]["path"],
                "kind": g["target"]["kind"],
                "name": g["target"]["name"],
                "field": g["field"],
                "previous": g["previous"],
                "current": g["current"],
                "commit": g["commit"],
                "principal": g["principal"],
                "committed_at": g["committed_at"],
                "message": g["message"],
                "change_record": g.get("change_record"),
            }
            for g in git
        ]
    )
    target = git[0]["target"]
    emergency = next(g for g in git if g["commit"] != "a41f9c2")
    blanket = repo.patch(
        target,
        [
            {"path": model.MAX_CONNECTIONS, "expected_current": "20", "desired": "200"},
            {"path": PENDING, "expected_current": emergency["current"], "desired": emergency["previous"]},
        ],
    )
    repo.push_branch("blanket", target, blanket["content"], "plain revert")
    ci = repo.ci("blanket", target, [model.MAX_CONNECTIONS])
    assert ci["passed"] is False
    assert next(c for c in ci["checks"] if c["name"] == "only_intended_fields")["detail"]["unexpected"] == [PENDING]
    # A plan that still believes the field holds its pre-emergency value: HEAD moved on, so it is never overwritten.
    stale = repo.patch(target, [{"path": PENDING, "expected_current": emergency["previous"], "desired": "2048"}])
    assert PENDING in stale["preserved"] and not stale["changed"]
    assert stale["preserved"][PENDING]["head"] == emergency["current"]


def test_sync_window_holds_the_sync_until_the_window_ends(env, fixtures_present):
    doc, git = variant("gitops-sync-window")
    iid = env.open(
        "corrected/G", "a41f9c2", context=doc["context"], changes=[g for g in git if g["commit"] == "a41f9c2"]
    )
    oob = env.d({"type": "propose_plan", "incident_id": iid}).body
    assert oob["combined"] == "HELD"  # out-of-band during a deny window: held, not a conflict
    env.plan_and_execute(iid, rung="open_revert_pr")
    env.worker().drain()
    review(env, iid)
    env.worker().drain()
    _, saga = saga_of(env, iid)
    sync = [s for s in saga["steps"] if s["step"] == "sync"]
    assert [s["status"] for s in sync] == ["held", "ok"]
    assert sync[0]["receipt"]["until"] == "2026-12-03T04:00:00+06:00"
    assert "no active conflict" in sync[0]["receipt"]["label"]
    assert sync[1]["receipt"]["synced_at"] >= "2026-12-02T22:00:00+00:00"  # 04:00 BST


def test_flux_slow_out_of_band_fix_is_predicted_to_regress_and_the_pr_path_holds(env, fixtures_present):
    doc, git = variant("gitops-flux-slow")
    iid = env.open(
        "corrected/G", "a41f9c2", context=doc["context"], changes=[g for g in git if g["commit"] == "a41f9c2"]
    )
    env.plan_and_execute(iid)  # out-of-band roll_back (Flux has no self-heal, so it is not refused)
    env.worker().drain()
    doc_now = env.doc(iid)
    assert doc_now["status"] == "PLANNING"  # never verified: Git still holds the cause
    last = doc_now["verifications"][-1]
    assert last["cause_removed"] is False and last["route"] == "replan"
    assert "Git desired state still holds the cause" in last["evidence"][0]["cause_removed"]["reason"]
    env.plan_and_execute(iid, key="K-pr", rung="open_revert_pr")
    env.worker().drain()
    review(env, iid)
    env.worker().drain()
    ver = env.doc(iid)["verification"]
    assert ver and (ver["cause_removed"], ver["symptom_resolved"], ver["hold"]) == (True, True, True)
    assert ver["evidence"][0]["hold"]["required_seconds"] == 12 * 60  # outlasts the 10 m reconcile interval
    action_id = [a for a, e in env.doc(iid)["executions"].items() if e["status"] == "applied"][-1]
    synced = [s for s in env.doc(iid)["sagas"][action_id]["steps"] if s["step"] == "sync"][-1]
    assert synced["status"] == "ok" and synced["receipt"]["provenance"] == "simulated"


def test_controller_revert_of_an_applied_fix_fires_and_clears_the_alert(env, fixtures_present):
    iid = env.open("corrected/A", "a41f9c2")
    ctx = env.worker().plant_context(env.svc.commands.state(iid))
    # The live object is owned by a self-healing controller whose Git state still holds the cause.
    env.svc.plant.prepare(
        {
            **ctx,
            "desired": dict(ctx["current"]),
            "controllers": [
                {"name": "argocd", "path": "infra/mesh", "self_heal": True, "self_heal_backoff_seconds": [2, 6, 18]}
            ],
        }
    )
    env.plan_and_execute(iid)
    env.worker().drain()
    alerts = [a for a in env.store.data["alerts"] if a["name"] == "controller_reverted_action"]
    assert alerts and alerts[0]["state"] == "firing" and alerts[0]["evidence"]["how"] == "self-heal"
    assert "alert_fired" in [e["type"] for e in env.store.events("platform:alerts")]
    env.svc.plant.set_desired(iid, {model.MAX_CONNECTIONS: "200", model.MAX_PENDING: "1024"}, "fix-merged")
    env.svc.plant.advance(iid, 2)
    env.worker().alerts.controller_aligned(iid, "desired state merged and synced")
    assert alerts[0]["state"] == "cleared"


def test_rejected_pr_is_compensated_in_reverse_and_escalates(env, fixtures_present):
    iid = env.open("corrected/G", "a41f9c2")
    env.plan_and_execute(iid, rung="open_revert_pr")
    env.worker().drain()
    action_id, saga = saga_of(env, iid)
    review(env, iid, decision="reject")
    env.worker().drain()
    doc = env.doc(iid)
    comp = [s["step"] for s in doc["sagas"][action_id]["steps"] if s["compensation"]]
    assert comp == ["close_pr", "delete_branch"] and doc["status"] == "ESCALATED"
    assert GitRepo(env.git_root).branch_sha(saga["pr"]["branch"]) is None
    assert "saga_compensated" in env.types(iid)


def test_unreviewed_pr_times_out_and_is_never_auto_merged(env, fixtures_present):
    iid = env.open("corrected/G", "a41f9c2")
    env.plan_and_execute(iid, rung="open_revert_pr")
    env.worker().drain()
    head = GitRepo(env.git_root).log(1)
    env.clock.advance(minutes=env.svc.policy.approval_timeout_minutes + 1)
    env.worker().drain()
    assert env.doc(iid)["status"] == "ESCALATED"
    assert GitRepo(env.git_root).log(1) == head  # main untouched


def test_kill_switch_before_merge_compensates(env, fixtures_present):
    iid = env.open("corrected/G", "a41f9c2")
    env.plan_and_execute(iid, rung="open_revert_pr")
    env.worker().drain()
    review(env, iid)
    env.d({"type": "set_kill_switch", "on": True, "rationale": "drill"})
    head = GitRepo(env.git_root).log(1)
    env.worker().drain()
    assert env.doc(iid)["status"] == "ESCALATED" and GitRepo(env.git_root).log(1) == head


class KilledWorker(BaseException):
    """The worker process dies; not an Exception, so nothing inside the worker can catch it."""


def test_worker_killed_between_branch_and_pr_resumes_without_duplicates(env, fixtures_present):
    """Checklist 5.12: crash after the branch step, before the PR record; the next worker resumes by inspection."""
    iid = env.open("corrected/G", "a41f9c2")
    env.plan_and_execute(iid, rung="open_revert_pr")
    w1 = env.worker("worker-1")
    real = w1.saga._step

    def dies_at_pr(iid_, action_id, step, *a, **k):
        if step == "pr_opened":
            raise KilledWorker()
        return real(iid_, action_id, step, *a, **k)

    w1.saga._step = dies_at_pr
    with pytest.raises(KilledWorker):
        w1.drain()
    _, saga = saga_of(env, iid)
    assert [s["step"] for s in saga["steps"]] == ["patch", "branch"]
    env.clock.advance(seconds=31)  # the lease expires
    env.worker("worker-2").drain()
    _, saga = saga_of(env, iid)
    steps = [s["step"] for s in saga["steps"]]
    assert steps == ["patch", "branch", "pr_opened"] and saga["status"] == "awaiting_review"
    branches = GitRepo(env.git_root)._git("branch", "--list", "chabagan/*").split()
    assert branches == [saga["pr"]["branch"]]  # one branch, one PR record
