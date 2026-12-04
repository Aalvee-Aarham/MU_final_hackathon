"""TEST-ONLY harness: one shared in-memory store, API-side services and worker executors on a fixed clock. Which commit
is the cause is chosen by each test from the organizer fixtures (oracle knowledge); nothing here is used by `src/`."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ops.adapters import policy_config
from ops.adapters.clock import FixedClock
from ops.application.execution import Executor
from ops.domain.capabilities import Actor
from ops.entrypoints import bootstrap
from support import fixture_facts as ff
from support.memory_store import MemoryStore

SYS, AGENT = Actor("pipeline", "system"), Actor("agent", "agent")
SRE, PLAT = Actor("sre.rahim", "sre"), Actor("platform.nadia", "platform")
POLICY = policy_config.load()


@dataclass
class Env:
    store: MemoryStore
    clock: FixedClock
    svc: bootstrap.Services
    git_root: Path
    workers: dict[str, Executor] = field(default_factory=dict)

    def worker(self, owner: str = "worker-1", **cfg: Any) -> Executor:
        if owner not in self.workers:
            self.workers[owner] = bootstrap.build_worker(self.svc, owner, git_root=self.git_root, **cfg)
        return self.workers[owner]

    def d(self, cmd: dict[str, Any], actor: Actor = SRE):
        return self.svc.commands.dispatch(cmd, actor)

    def doc(self, iid: str) -> dict[str, Any]:
        return self.svc.queries.incident(iid)

    def types(self, iid: str) -> list[str]:
        return [e["type"] for e in self.store.events(f"incident:{iid}")]

    def open(
        self,
        dataset: str,
        commit: str,
        *,
        context: dict | None = None,
        cause: dict | None = None,
        changes: list | None = None,
        mechanism: str = "config_capacity_limit",
    ) -> str:
        run = self.svc.runs.start({"source": "fixture", "dataset": dataset}, SRE)
        cmd = ff.open_command(ff.compact_doc(dataset), run_id=run["run_id"])
        if context is not None:
            cmd["context"] = context
        iid = self.d(cmd, SYS).body["incident_id"]
        c = cause or (
            ff.candidate(changes, mechanism=mechanism)
            if changes
            else ff.compact_cause(dataset, commit, mechanism=mechanism)
        )
        self.d({"type": "propose_attribution", "incident_id": iid, "decision": "propose", "candidates": [c]}, AGENT)
        self.d(
            {
                "type": "review_attribution",
                "incident_id": iid,
                "decision": "confirm",
                "candidate_id": c["candidate_id"],
                "rationale": "evidence matches",
            }
        )
        return iid

    def plan_and_execute(self, iid: str, key: str = "K-1", rung: str | None = None) -> dict[str, Any]:
        p = self.d({"type": "propose_plan", "incident_id": iid, **({"rung": rung} if rung else {})}).body
        if p["combined"] == "AWAITING_APPROVAL":
            self.d({"type": "approve", "incident_id": iid, "plan_digest": p["digest"], "rationale": "ok"}, PLAT)
        r = self.d(
            {
                "type": "execute",
                "incident_id": iid,
                "plan_id": p["plan_id"],
                "action_id": p["guard_results"][0]["action_id"],
                "idempotency_key": key,
            }
        )
        assert r.status_code == 202, r.body
        return p


def make(tmp_path: Path) -> Env:
    clock = FixedClock(datetime(2026, 12, 4, 4, 0, tzinfo=UTC))
    store = MemoryStore(clock)
    return Env(store, clock, bootstrap.build(store, clock, POLICY), tmp_path / "gitops")
