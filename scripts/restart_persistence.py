"""Restart-persistence drill (R5/R17, issue #6 task 3): full demo-down -> demo-up while an action is in flight.

Through the load balancer only: open scenario E, correct the cause (pod_crash on the crashed pod), plan, approve,
execute, then stop the whole stack (APIs, worker, PostgreSQL) right after the 202 and start it again. Afterwards the
incident, its approval and its execution must still be there, exactly one effect must exist, the same idempotency key
must replay without a second effect, a human can close, and `rebuild --verify` must match the stored projections.

    uv run --directory backend python ../scripts/restart_persistence.py      # needs demo-up running and .env
Evidence: artifacts/evidence/restart-persistence/manifest.json (exit 0 only if every check holds).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
LB = f"http://127.0.0.1:{os.environ.get('LB_PORT', '8080')}"
OUT = ROOT / "artifacts" / "evidence" / "restart-persistence"
SRE = {"X-Demo-User": "sre.drill", "X-Demo-Role": "sre"}
PLAT = {"X-Demo-User": "platform.drill", "X-Demo-Role": "platform"}
POD = "payments-api-7d9f8c6b5-x4k2p"  # the crashed pod named in scenario E's own evidence (the human's reading)
log: list[dict] = []


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def call(method: str, path: str, who: dict | None = None, body: dict | None = None, **kw) -> httpx.Response:
    r = httpx.request(method, LB + path, headers={**(who or {}), **kw.pop("headers", {})}, json=body, timeout=30)
    log.append({"at": now(), "req": f"{method} {path}", "status": r.status_code})
    return r


def wait(pred, what: str, timeout: float = 180):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if v := pred():
                return v
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise SystemExit(f"timed out waiting for {what}")


def doc(iid: str) -> dict:
    r = call("GET", f"/incidents/{iid}", SRE)
    return r.json() if r.status_code == 200 else {}


def sh(*cmd: str) -> int:
    t = time.time()
    rc = subprocess.run(cmd, check=False, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    log.append({"at": now(), "cmd": " ".join(cmd), "exit": rc, "seconds": round(time.time() - t, 1)})
    return rc


def main() -> int:
    run = call("POST", "/runs", SRE, {"source": "fixture", "dataset": "corrected/E"}).json()
    iid = f"INC-{run['run_id'].removeprefix('R-')}"
    wait(lambda: (d := doc(iid)) and (d["attribution"]["declined"] or d["attribution"]["proposals"]), "attribution")
    refs = [r["alias"] for r in doc(iid)["evidence"]["records"] if POD in r["summary"]][:1] or ["E1"]
    cand = {
        "candidate_id": "H1",
        "mechanism": "pod_crash",
        "target": {"kind": "Pod", "name": POD},
        "evidence_refs": refs,
        "ruled_out": ["no config or deploy change explains the signature"],
    }
    assert (
        call(
            "POST",
            f"/incidents/{iid}/attribution",
            SRE,
            {"decision": "correct", "candidate": cand, "rationale": "restart drill"},
        ).status_code
        == 200
    )
    plan = call("POST", f"/incidents/{iid}/plans", SRE, {}).json()
    action_id = plan["guard_results"][0]["action_id"]
    assert (
        call(
            "POST", f"/incidents/{iid}/approvals", PLAT, {"plan_digest": plan["digest"], "rationale": "restart drill"}
        ).status_code
        == 200
    )
    body = {"plan_id": plan["plan_id"], "action_id": action_id}
    first = call("POST", f"/incidents/{iid}/actions", SRE, body, headers={"Idempotency-Key": "RESTART-1"})
    assert first.status_code == 202, first.text
    before = doc(iid)

    down = sh("bash", "scripts/demo-down.sh")  # mid-incident: right after the 202, worker may not have run yet
    up = sh("bash", "scripts/demo-up.sh")
    wait(lambda: call("GET", "/readyz").status_code == 200, "LB ready after restart")

    after = wait(
        lambda: (
            (d := doc(iid))
            and d["executions"].get(action_id, {}).get("status") == "applied"
            and d["verifications"]
            and d
        ),
        "execution applied after restart",
    )
    again = call("POST", f"/incidents/{iid}/actions", SRE, body, headers={"Idempotency-Key": "RESTART-1"})
    events = call("GET", f"/history/{iid}", SRE).json()["events"]  # read after the repeated execute
    executed = [e for e in events if e.get("type") == "action_executed"]
    closed = call("POST", f"/incidents/{iid}/closure", SRE, {"rationale": "replica quarantined; verified"}).json()
    rebuild = subprocess.run(
        ["uv", "run", "python", "-m", "ops.entrypoints.cli", "rebuild", "--verify"],
        check=False,
        cwd=ROOT / "backend",
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "DATABASE_URL": os.environ.get("DATABASE_URL", "postgresql://ops:ops@127.0.0.1:55432/chabagan"),
        },
    )
    report = json.loads(rebuild.stdout or "{}")

    checks = {
        "incident_survived_restart": after["incident_id"] == iid and after["opened_at"] == before["opened_at"],
        "approval_survived_restart": len(after["approvals"]) == len(before["approvals"]) >= 1,
        "exactly_one_effect": len(executed) == 1 and after["executions"][action_id]["status"] == "applied",
        "same_key_replays_no_second_effect": again.status_code in (200, 202) and len(executed) == 1,
        "human_closed_after_restart": closed.get("status") == "RESOLVED",
        "rebuild_verify_equal": rebuild.returncode == 0 and report.get("equal") is True,
        "stack_restarted": down == 0 and up == 0,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {
        "drill": "demo-down -> demo-up with an execution in flight (scenario E, corrected cause)",
        "requirement_ids": ["R5", "R6", "R17"],
        "incident_id": iid,
        "action_id": action_id,
        "idempotency_key": "RESTART-1",
        "status_before": before["status"],
        "execution_before": before["executions"].get(action_id, {}).get("status"),
        "status_after": after["status"],
        "execution_after": after["executions"][action_id]["status"],
        "receipt_after": after["executions"][action_id].get("receipt"),
        "second_execute": {"status": again.status_code, "body": again.json()},
        "closure": closed,
        "rebuild_verify": report,
        "checks": checks,
        "passed": all(checks.values()),
        "timeline": log,
        "command": "uv run --directory backend python ../scripts/restart_persistence.py",
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    print(json.dumps(checks, indent=2))
    return 0 if manifest["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
