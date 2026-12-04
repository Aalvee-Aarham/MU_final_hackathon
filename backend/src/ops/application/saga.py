"""Git-native remediation saga (R11, D15, plan.md §8.8 / stream-3B §8).

| # | step                 | receipt                         | compensation (reverse order)            |
|---|----------------------|---------------------------------|-----------------------------------------|
| 1 | field-level patch    | dry-run diff + untouched fields | none                                    |
| 2 | branch + commit      | branch SHA                      | delete our branch                       |
| 3 | PR record            | PR id + diff digest             | close the PR                            |
| 4 | human review         | pr_reviewed (platform, digest)  | close PR; timeout -> escalate           |
| 5 | CI (simulated)       | checks                          | close PR, delete branch                 |
| 6 | merge (never forced) | merge SHA                       | a NEW revert PR that needs approval     |
| 7 | controller sync      | live == desired                 | escalate on timeout                     |
| 8 | verify               | handled by verify_action        | -> PLANNING or ESCALATED                |

Every step is recorded as a `saga_step` event through IncidentCommand and is idempotent, so a restarted worker
resumes by inspecting the incident's saga record, the branch and the merge state. The model is never the reviewer
(review_pr is a platform-role capability) and nothing is merged without that review.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any

from ops.domain.ports import ControllerStatus, GitOps

from .execution import WORKER, Executor, Outcome

SYNC_HORIZON_MINUTES = 6 * 60  # simulated minutes to wait for the controller, covering a 3 h deny window
POLL = timedelta(seconds=30)  # real-time re-check of a pending CI status or controller sync


class Saga:
    def __init__(
        self,
        executor: Executor,
        git: GitOps,
        review_timeout_minutes: int = 60,
        git_for: Callable[[str], GitOps] | None = None,
        controller: ControllerStatus | None = None,
        controller_timeout_minutes: int = 15,
    ) -> None:
        self.x, self.git, self.git_for = executor, git, git_for
        self.review_timeout = timedelta(minutes=review_timeout_minutes)
        # A real controller (Argo CD): "synced" is recorded only when it reports the merge SHA Synced.
        self.controller, self.controller_timeout = controller, timedelta(minutes=controller_timeout_minutes)

    def _git(self, incident_id: str) -> GitOps:
        """One desired-state repository per incident, seeded from that incident's own change history."""
        return self.git_for(incident_id) if self.git_for else self.git

    # ---- helpers ------------------------------------------------------------------------------------------------

    def _step(
        self,
        iid: str,
        action_id: str,
        step: str,
        status: str,
        receipt: Mapping[str, Any] | None = None,
        *,
        pr: Mapping[str, Any] | None = None,
        saga_status: str | None = None,
        compensation: bool = False,
    ) -> None:
        cmd: dict[str, Any] = {
            "type": "record_saga_step",
            "incident_id": iid,
            "action_id": action_id,
            "step": step,
            "status": status,
            "receipt": dict(receipt or {}),
            "compensation": compensation,
        }
        if pr is not None:
            cmd["pr"] = dict(pr)
        if saga_status is not None:
            cmd["saga_status"] = saga_status
        with self.x.telemetry.span(f"saga.{step}", {"incident.id": iid, "action.id": action_id, "status": status}):
            self.x.commands.dispatch(cmd, WORKER)

    @staticmethod
    def _done(saga: Mapping[str, Any] | None, step: str) -> dict[str, Any] | None:
        for s in reversed((saga or {}).get("steps") or []):
            if s["step"] == step and s["status"] == "ok" and not s["compensation"]:
                return s
        return None

    @staticmethod
    def branch_name(iid: str, action: Mapping[str, Any]) -> str:
        return f"chabagan/{iid}/{action['digest'][:12]}"

    def _history(self, state: Mapping[str, Any]) -> list[dict[str, Any]]:
        cand = state["attribution"]["confirmed"] or {}
        out = []
        for c in list(cand.get("changes") or []) + list(state.get("observed_changes") or []):
            t = c.get("target") or {}
            if c.get("field") and t.get("path"):
                out.append(
                    {
                        "path": t["path"],
                        "kind": t.get("kind"),
                        "name": t.get("name"),
                        "field": c["field"],
                        "previous": c.get("previous"),
                        "current": c.get("current"),
                        "commit": c.get("commit"),
                        "principal": c.get("principal"),
                        "committed_at": c.get("committed_at"),
                        "message": c.get("message"),
                        "change_record": c.get("change_record"),
                    }
                )
        return out

    def _fail(self, iid: str, action_id: str, branch: str | None, why: str, receipt: Mapping[str, Any]) -> Outcome:
        """Compensate completed steps in reverse, then record the failed effect (escalates the incident)."""
        state = self.x.commands.state(iid)
        saga = state["sagas"].get(action_id) or {}
        if saga.get("pr"):
            self._step(
                iid,
                action_id,
                "close_pr",
                "ok",
                {"pr_id": saga["pr"].get("pr_id"), "why": why},
                compensation=True,
                saga_status="compensated",
            )
        if branch and self._git(iid).delete_branch(branch):
            self._step(
                iid, action_id, "delete_branch", "ok", {"branch": branch}, compensation=True, saga_status="compensated"
            )
        self.x._record(iid, action_id, "failed", {**receipt, "saga": "compensated"}, reason=why)
        return Outcome("done", {"saga": "compensated", "why": why})

    # ---- entry points --------------------------------------------------------------------------------------------

    def start(
        self, payload: Mapping[str, Any], row: Mapping[str, Any], state: Mapping[str, Any], check: Mapping[str, Any]
    ) -> Outcome:
        """execute_action on the git channel: steps 1-3, then wait for the human review (this row is the timer)."""
        iid, action_id = payload["incident_id"], payload["action_id"]
        action = check["action"]
        saga = state["sagas"].get(action_id)
        if saga and saga.get("status") == "awaiting_review":
            opened = datetime.fromisoformat(self._done(saga, "pr_opened")["receipt"]["opened_at"])
            if saga.get("review") is None and self.x.clock.now() >= opened + self.review_timeout:
                return self._fail(
                    iid,
                    action_id,
                    saga["pr"].get("branch"),
                    "PR review timed out; never auto-merged",
                    {"pr_id": saga["pr"].get("pr_id")},
                )
            return Outcome("done", {"saga": "awaiting_review"})
        if self.x._kill_switch():
            self.x._record(iid, action_id, "refused", {"guard": "kill_switch"}, reason="kill switch is on")
            return Outcome("done", {"outcome": "refused", "why": "kill_switch"})
        if not check["ok"]:
            self.x._record(
                iid,
                action_id,
                "refused",
                {"code": check.get("code"), "blocking": check.get("blocking")},
                reason=f"guard re-check before opening the PR: {check['reason']}",
            )
            return Outcome("done", {"outcome": "refused", "why": check.get("code")})
        self._git(iid).seed(self._history(state))
        target = action["target"]
        branch = self.branch_name(iid, action)
        patch = self._git(iid).patch(target, action["changes"])
        if not self._done(saga, "patch"):
            self._step(
                iid,
                action_id,
                "patch",
                "ok" if patch["changed"] else "failed",
                {
                    k: patch[k]
                    for k in ("path", "base_sha", "diff", "diff_digest", "changed", "preserved", "already", "untouched")
                },
                saga_status="running",
            )
        if not patch["changed"]:
            why = "nothing to change: HEAD no longer holds the expected values (stale precondition)"
            return self._fail(iid, action_id, None, why, {"preserved": patch["preserved"]})
        message = (
            f"cha-bagan-ops: restore {', '.join(patch['changed'])} on {target.get('name')}\n\n"
            f"Incident: {iid}\nAction: {action_id}\nAction-Digest: {action['digest']}\n"
            + "".join(
                f"Preserved: {p} (changed later by {v['last_commit'].get('sha')})\n"
                for p, v in patch["preserved"].items()
            )
        )
        pushed = self._git(iid).push_branch(branch, target, patch["content"], message)
        if not self._done(saga, "branch"):
            self._step(iid, action_id, "branch", "ok", pushed)
        pr = {
            "pr_id": f"#{pushed['pr_number']}" if pushed.get("pr_number") else f"PR-{action['digest'][:8]}",
            "branch": branch,
            "diff_digest": patch["diff_digest"],
            "title": message.splitlines()[0],
            "diff": patch["diff"],
            "preserved": patch["preserved"],
            "evidence_refs": action.get("evidence_refs"),
            "provenance": pushed.get("provenance") or "simulated PR record (local bare repo)",
            **({"url": pushed["pr_url"]} if pushed.get("pr_url") else {}),
        }
        opened_at = self.x.clock.now()
        self._step(
            iid,
            action_id,
            "pr_opened",
            "ok",
            {"pr_id": pr["pr_id"], "opened_at": opened_at.isoformat()},
            pr=pr,
            saga_status="awaiting_review",
        )
        return Outcome("pending", {"saga": "awaiting_review", "pr_id": pr["pr_id"]}, opened_at + self.review_timeout)

    def step(self, payload: Mapping[str, Any], row: Mapping[str, Any]) -> Outcome:
        iid, action_id, op = payload["incident_id"], payload["action_id"], payload.get("op")
        state = self.x.commands.state(iid)
        saga = state["sagas"].get(action_id)
        if saga is None:
            return Outcome("dead", {"error": "NOT_FOUND", "message": f"no saga for {action_id}"})
        branch = (saga.get("pr") or {}).get("branch")
        if (state["executions"].get(action_id) or {}).get("status") != "queued":
            return Outcome("done", {"note": "execution already settled"})
        if op == "abort":
            return self._fail(iid, action_id, branch, "PR rejected by the reviewer", {"pr_id": saga["pr"]["pr_id"]})
        if op != "resume":
            return Outcome("dead", {"error": "VALIDATION_ERROR", "message": f"unknown saga op {op!r}"})
        return self._after_review(iid, action_id, state, saga, branch)

    def _controller_gate(
        self,
        iid: str,
        action_id: str,
        saga: Mapping[str, Any],
        merge_receipt: Mapping[str, Any],
        merge_sha: str,
    ) -> Outcome | dict[str, Any]:
        """Step 7 against a real controller: the observed sync record, or an Outcome (wait / give up). A merge is not
        an application; an unreadable or other-revision status is never taken as synced."""
        now = self.x.clock.now()
        try:
            st = dict(self.controller.status()) if self.controller else {}
        except Exception as exc:  # noqa: BLE001 - an unreachable controller is "not observed", never "synced"
            st = {"sync": "unknown", "error": type(exc).__name__}
        if st.get("sync") == "Synced" and st.get("revision") == merge_sha:
            return {
                "revision": merge_sha,
                "synced_at": now.isoformat(),
                "provenance": "argocd",
                "health": st.get("health"),
                "app": st.get("app"),
            }
        started = datetime.fromisoformat(str(merge_receipt.get("merged_at") or now.isoformat()))
        if now >= started + self.controller_timeout:
            why = (
                f"merged {merge_sha[:8]} but Argo CD did not report it Synced within "
                f"{int(self.controller_timeout.total_seconds() // 60)} min (last: {st.get('sync')} at "
                f"{str(st.get('revision'))[:8]})"
            )
            self._step(iid, action_id, "sync", "failed", {"revision": merge_sha, "observed": st, "why": why})
            self.x._record(iid, action_id, "uncertain", {"channel": "git", "merge_sha": merge_sha}, reason=why)
            return Outcome("done", {"saga": "sync_not_observed", "merge_sha": merge_sha})
        waiting = [s for s in saga.get("steps") or [] if s["step"] == "sync" and s["status"] == "held"]
        if not waiting:  # recorded once; the outbox row re-checks every POLL
            receipt = {
                "revision": merge_sha,
                "observed": st,
                "provenance": "argocd",
                "label": "awaiting Argo CD to report the merge Synced",
            }
            self._step(iid, action_id, "sync", "held", receipt)
        return Outcome("pending", {"saga": "awaiting_controller_sync"}, now + POLL)

    def _after_review(
        self, iid: str, action_id: str, state: Mapping[str, Any], saga: Mapping[str, Any], branch: str
    ) -> Outcome:
        check = self.x.commands.recheck(iid, action_id)
        action = check["action"]
        target = action["target"]
        if self.x._kill_switch():
            return self._fail(iid, action_id, branch, "kill switch turned on before the merge", {})
        patch_step = self._done(saga, "patch") or {}
        intended = list((patch_step.get("receipt") or {}).get("changed") or {})
        # step 5: CI
        ci = self._done(saga, "ci")
        if ci is None:
            result = self._git(iid).ci(branch, target, intended)
            if result.get("pending"):  # a hosted CI still running: wait, never treat as pass or fail
                return Outcome("pending", {"saga": "awaiting_ci"}, self.x.clock.now() + POLL)
            self._step(iid, action_id, "ci", "ok" if result["passed"] else "failed", result)
            if not result["passed"]:
                return self._fail(iid, action_id, branch, "CI rejected the change", result)
        # step 6: merge
        merged = self._done(saga, "merge")
        if merged is None:
            m = self._git(iid).merge(
                branch, f"Merge {branch} (reviewed {saga['review']['diff_digest'][:12]} by {saga['review']['by']})"
            )
            m = {**m, "merged_at": self.x.clock.now().isoformat()}  # worker clock: the controller deadline's start
            self._step(iid, action_id, "merge", "ok", m, saga_status="merged")
            merged = {"receipt": m}
        merge_sha = merged["receipt"]["merge_sha"]
        observed = None
        if self.controller is not None:
            gate = self._controller_gate(iid, action_id, saga, merged["receipt"], merge_sha)
            if isinstance(gate, Outcome):
                return gate
            observed = gate
        # step 7: controller sync (simulated controller, deny windows respected, accelerated replay clock)
        changed = (patch_step.get("receipt") or {}).get("changed") or {}
        desired = {p: v["to"] for p, v in changed.items()}
        if self.x.plant.snapshot(iid) is None:  # desired state before our merge: the cause values in Git
            self.x.plant.prepare(self.x.plant_context(state, {p: v["from"] for p, v in changed.items()}))
        self.x.plant.set_desired(iid, desired, merge_sha)
        held_reported = False
        for _ in range(SYNC_HORIZON_MINUTES):
            adv = self.x.plant.advance(iid, 1)
            skipped = [e for e in adv["events"] if e.get("event") == "sync-skipped"]
            if skipped and not held_reported:
                self._step(
                    iid,
                    action_id,
                    "sync",
                    "held",
                    {
                        "reason": skipped[0]["reason"],
                        "until": skipped[0].get("until"),
                        "label": "deny sync window: HOLD, no active conflict",
                    },
                )
                held_reported = True
            if adv["synced"]:
                self._step(
                    iid,
                    action_id,
                    "sync",
                    "ok",
                    observed or {"revision": merge_sha, "synced_at": adv["now"], "provenance": "simulated"},
                    saga_status="synced",
                )
                preserved = (patch_step.get("receipt") or {}).get("preserved") or {}
                receipt = {
                    "channel": "git",
                    "merge_sha": merge_sha,
                    "branch": branch,
                    "applied_at": adv["now"],
                    "pr_id": saga["pr"]["pr_id"],
                    "provenance": "argocd sync observed; post-action data simulated (D16)"
                    if observed
                    else "simulated controller sync",
                    "preserved_values": {p: v["head"] for p, v in preserved.items()},
                }
                status = self.x._record(iid, action_id, "applied", receipt)
                self.x.alerts.controller_aligned(iid, f"desired state merged ({merge_sha[:8]}) and synced")
                return Outcome("done", {"saga": "synced", "merge_sha": merge_sha, "incident_status": status})
        why = (
            f"merged {merge_sha[:8]} but no controller applied it within {SYNC_HORIZON_MINUTES} simulated minutes"
            " (no owning controller, or sync kept deferred)"
        )
        self._step(iid, action_id, "sync", "failed", {"revision": merge_sha, "why": why})
        self.x._record(iid, action_id, "uncertain", {"channel": "git", "merge_sha": merge_sha}, reason=why)
        return Outcome("done", {"saga": "sync_not_observed", "merge_sha": merge_sha})
