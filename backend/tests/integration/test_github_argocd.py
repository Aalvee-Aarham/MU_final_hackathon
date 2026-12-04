"""GitHub GitOps adapter and Argo CD sync gate (roadmap #3).

The adapter implements the same GitOps port as the local bare repo, over the GitHub REST API: field-level patch from
main, branch + commit + a real pull request, CI = GitHub's combined status plus our own field checks, merge through the
PR API pinned to the reviewed head SHA (never forced), and it never seeds or rewrites a real repository. With an
Argo CD status source configured, the saga records "synced" only when Argo CD reports the merge SHA Synced; until
then the outbox row waits, up to a deadline. Runs against tests/support/fake_github.py through httpx.MockTransport."""

from __future__ import annotations

import httpx
import pytest
import yaml
from support import fake_github as fg
from support import worker_env as we

from ops.adapters.remediation import gitpr
from ops.adapters.remediation.argocd import ArgoCd
from ops.adapters.remediation.github import GitHubRepo
from ops.application.saga import Saga
from ops.domain.errors import DomainError
from ops.entrypoints import bootstrap

PATH = "destinationrules/ledger-service.yaml"
TARGET = {"kind": "DestinationRule", "name": "ledger-service", "repository": "infra/mesh", "path": PATH}
MAXC = "trafficPolicy.connectionPool.tcp.maxConnections"
PEND = "trafficPolicy.connectionPool.http.http1MaxPendingRequests"
CHANGES = [{"path": MAXC, "expected_current": "20", "desired": "200"}]


def doc_text(maxc="20", pend="10") -> str:
    doc = {
        "apiVersion": "networking.istio.io/v1",
        "kind": "DestinationRule",
        "metadata": {"name": "ledger-service"},
        "spec": {"host": "ledger-service"},
    }
    gitpr._set(doc, MAXC, maxc)
    gitpr._set(doc, PEND, pend)
    return yaml.safe_dump(doc, sort_keys=False)


def repo(fake) -> GitHubRepo:
    return GitHubRepo(fake.repo, fg.TOKEN, client=fake.client())


def test_patch_branch_pr_ci_merge_cycle():
    fake = fg.FakeGitHub(files={PATH: doc_text()})
    gh = repo(fake)
    gh.seed([{"anything": 1}])  # a real repository is never seeded or rewritten
    assert fake.main_text(PATH) == doc_text()
    p = gh.patch(TARGET, CHANGES)
    assert p["changed"] == {MAXC: {"from": "20", "to": "200"}} and "maxConnections: 200" in p["diff"]
    assert PEND.split(".")[-1] in " ".join(p["untouched"]) and len(p["diff_digest"]) == 64
    pushed = gh.push_branch("chabagan/INC-1/abc", TARGET, p["content"], "restore maxConnections\n\nIncident: INC-1")
    assert pushed["created"] and pushed["pr_number"] == 1 and pushed["pr_url"].endswith("/pull/1")
    again = gh.push_branch("chabagan/INC-1/abc", TARGET, p["content"], "restore maxConnections")
    assert not again["created"] and again["pr_number"] == 1 and len(fake.pulls) == 1  # idempotent
    ci = gh.ci("chabagan/INC-1/abc", TARGET, [MAXC])
    assert ci["passed"] and {c["name"] for c in ci["checks"]} >= {
        "path_allowlist",
        "only_intended_fields",
        "github_status",
    }
    m = gh.merge("chabagan/INC-1/abc", "Merge (reviewed abc by platform)")
    assert not m["already"] and m["merge_sha"] == fake.refs["main"]
    assert gh.head_values(TARGET, [MAXC, PEND]) == {MAXC: "200", PEND: "10"}
    assert gh.merge("chabagan/INC-1/abc", "again")["already"] is True
    assert gh.delete_branch("chabagan/INC-1/abc") is True and gh.delete_branch("chabagan/INC-1/abc") is False


@pytest.mark.parametrize(
    ("states", "passed", "pending"),
    [(["success"], True, False), (["failure"], False, False), (["pending"], False, True)],
)
def test_ci_combines_github_status(states, passed, pending):
    fake = fg.FakeGitHub(files={PATH: doc_text()})
    gh = repo(fake)
    p = gh.patch(TARGET, CHANGES)
    gh.push_branch("b1", TARGET, p["content"], "m")
    fake.statuses[fake.refs["b1"]] = states
    ci = gh.ci("b1", TARGET, [MAXC])
    assert (ci["passed"], bool(ci.get("pending"))) == (passed, pending)


def test_ci_rejects_a_change_to_an_unintended_field():
    fake = fg.FakeGitHub(files={PATH: doc_text()})
    gh = repo(fake)
    gh.push_branch("b2", TARGET, doc_text(maxc="200", pend="1024"), "m")
    ci = gh.ci("b2", TARGET, [MAXC])
    assert not ci["passed"]
    assert next(c for c in ci["checks"] if c["name"] == "only_intended_fields")["detail"]["unexpected"] == [PEND]


def test_merge_is_pinned_to_the_reviewed_head():
    fake = fg.FakeGitHub(files={PATH: doc_text()})
    gh = repo(fake)
    gh.push_branch("b3", TARGET, gh.patch(TARGET, CHANGES)["content"], "m")
    merge_body = None
    gh.merge("b3", "Merge")
    for r in fake.requests:
        if r.method == "PUT" and r.url.path.endswith("/merge"):
            merge_body = r.content
    assert merge_body and b'"sha"' in merge_body and b"force" not in merge_body


def test_auth_failure_is_degraded_and_never_echoes_the_token():
    fake = fg.FakeGitHub(files={PATH: doc_text()})
    gh = GitHubRepo(fake.repo, "wrong-token-xyz", client=fake.client())
    with pytest.raises(DomainError) as e:
        gh.head_values(TARGET, [MAXC])
    assert e.value.code == "DEGRADED_DEPENDENCY" and "401" in e.value.message
    assert "wrong-token-xyz" not in e.value.message + e.value.detail


def argo_client(states: list[dict]) -> httpx.Client:
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.headers["authorization"] == "Bearer argo-token"
        s = states[0] if len(states) == 1 else states.pop(0)
        return httpx.Response(
            200,
            json={
                "status": {
                    "sync": {"status": s["sync"], "revision": s["rev"]},
                    "health": {"status": s.get("health", "Healthy")},
                }
            },
        )

    return httpx.Client(transport=httpx.MockTransport(handler), base_url="https://argocd.test")


def test_argocd_status_is_read_from_the_application():
    argo = ArgoCd(
        "https://argocd.test", "infra-mesh", "argo-token", client=argo_client([{"sync": "Synced", "rev": "abc123"}])
    )
    assert argo.status() == {"sync": "Synced", "revision": "abc123", "health": "Healthy", "app": "infra-mesh"}


# ---- the saga on GitHub + Argo CD ---------------------------------------------------------------------------------


@pytest.fixture
def env(tmp_path):
    return we.make(tmp_path)


def _seeded_fake(env, iid) -> fg.FakeGitHub:
    """The real repository's main already holds the (bad) desired state; build it from the incident's history."""
    docs: dict[str, dict] = {}
    for r in Saga._history(None, env.svc.commands.state(iid)):  # type: ignore[arg-type]
        d = docs.setdefault(
            r["path"],
            {
                "apiVersion": "networking.istio.io/v1",
                "kind": r["kind"],
                "metadata": {"name": r["name"]},
                "spec": {"host": r["name"]},
            },
        )
        gitpr._set(d, r["field"], r["current"])
    return fg.FakeGitHub(files={p: yaml.safe_dump(d, sort_keys=False) for p, d in docs.items()})


def _review(env, iid):
    doc = env.doc(iid)
    action_id = list(doc["executions"])[-1]
    saga = doc["sagas"][action_id]
    env.d(
        {
            "type": "review_pr",
            "incident_id": iid,
            "action_id": action_id,
            "decision": "approve",
            "diff_digest": saga["pr"]["diff_digest"],
            "rationale": "diff reviewed",
        },
        we.PLAT,
    )
    return action_id


def test_saga_on_github_waits_for_argocd_to_report_the_merge_synced(env, fixtures_present):
    iid = env.open("corrected/G", "a41f9c2")
    fake = _seeded_fake(env, iid)
    states = [{"sync": "OutOfSync", "rev": "old"}]
    argo = ArgoCd("https://argocd.test", "infra-mesh", "argo-token", client=argo_client(states))
    worker = bootstrap.build_worker(env.svc, "worker-gh", git=repo(fake), controller=argo)
    env.plan_and_execute(iid, rung="open_revert_pr")
    worker.drain()
    action_id = _review(env, iid)
    pr = env.doc(iid)["sagas"][action_id]["pr"]
    assert pr["url"].endswith("/pull/1") and "github" in pr["provenance"]
    worker.drain()
    saga = env.doc(iid)["sagas"][action_id]
    assert [(s["step"], s["status"]) for s in saga["steps"]][-2:] == [("merge", "ok"), ("sync", "held")]
    assert saga["steps"][-1]["receipt"]["provenance"] == "argocd"
    assert env.doc(iid)["status"] == "EXECUTING"  # merged is not applied: the controller has not synced it
    states[0] = {"sync": "Synced", "rev": fake.refs["main"]}
    env.clock.advance(seconds=31)
    worker.drain()
    doc = env.doc(iid)
    sync = [s for s in doc["sagas"][action_id]["steps"] if s["step"] == "sync" and s["status"] == "ok"]
    assert sync and sync[0]["receipt"]["provenance"] == "argocd" and sync[0]["receipt"]["health"] == "Healthy"
    assert doc["status"] == "VERIFYING" and doc["verification"]["cause_removed"] is True


def test_saga_gives_up_when_argocd_never_syncs(env, fixtures_present):
    iid = env.open("corrected/G", "a41f9c2")
    fake = _seeded_fake(env, iid)
    argo = ArgoCd(
        "https://argocd.test", "infra-mesh", "argo-token", client=argo_client([{"sync": "OutOfSync", "rev": "old"}])
    )
    worker = bootstrap.build_worker(env.svc, "worker-gh", git=repo(fake), controller=argo)
    env.plan_and_execute(iid, rung="open_revert_pr")
    worker.drain()
    action_id = _review(env, iid)
    worker.drain()
    env.clock.advance(minutes=16)
    worker.drain()
    doc = env.doc(iid)
    assert ("sync", "failed") in [(s["step"], s["status"]) for s in doc["sagas"][action_id]["steps"]]
    assert doc["executions"][action_id]["status"] == "uncertain" and doc["status"] != "VERIFYING"
