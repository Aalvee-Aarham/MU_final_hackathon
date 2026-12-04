"""Write an evidence manifest for a real test run (plan.md §17). A diagram or screenshot is not proof; this is.

    uv run --project backend python scripts/evidence.py                       # backend suite
    uv run --project backend python scripts/evidence.py --label measured -- uv run pytest tests/unit -q

Writes artifacts/evidence/<run-id>/manifest.json (+ junit.xml and output.txt when the command is pytest).
The /evidence-matrix endpoint and the Learn page read these manifests.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
LABELS = ("implemented", "simulated", "measured", "proposed", "not tested")  # D23


def sha256_tree(path: Path) -> str | None:
    if not path.exists():
        return None
    h = hashlib.sha256()
    for p in sorted(path.rglob("*.json")) if path.is_dir() else [path]:
        h.update(p.relative_to(path if path.is_dir() else path.parent).as_posix().encode())
        h.update(p.read_bytes())
    return h.hexdigest()


def git(*args: str) -> str | None:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return r.stdout.strip() if r.returncode == 0 else None


def junit_steps(path: Path) -> list[dict]:
    if not path.exists():
        return []
    steps = []
    for case in ET.parse(path).getroot().iter("testcase"):
        outcome = "passed"
        for tag in ("failure", "error", "skipped"):
            if (el := case.find(tag)) is not None:
                outcome = {"failure": "failed", "error": "error", "skipped": "skipped"}[tag]
                msg = (el.get("message") or "")[:300]
                break
        else:
            msg = ""
        steps.append(
            {
                "step": f"{case.get('classname')}::{case.get('name')}",
                "expected": "passed",
                "observed": outcome,
                "detail": msg,
            }
        )
    return steps


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--label", choices=LABELS, default="implemented")
    ap.add_argument("--seed", default=None, help="fixture seed when the run used a re-seeded set")
    ap.add_argument("--fixtures", default=str(ROOT / "reference" / "official" / "fixtures"))
    ap.add_argument("--limitation", action="append", default=[], help="repeatable; recorded verbatim")
    ap.add_argument("command", nargs=argparse.REMAINDER, help="-- <command> (default: backend pytest suite)")
    a = ap.parse_args()

    now = datetime.now(UTC)
    run_id = now.strftime("%Y%m%dT%H%M%SZ")
    out = ROOT / "artifacts" / "evidence" / run_id
    out.mkdir(parents=True, exist_ok=True)
    cmd = [c for c in a.command if c != "--"] or ["uv", "run", "pytest", "tests", "-q", "-p", "no:warnings"]
    cwd = ROOT / "backend"
    junit = out / "junit.xml"
    if "pytest" in cmd and not any(c.startswith("--junitxml") for c in cmd):
        cmd = [*cmd, f"--junitxml={junit}"]
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
    (out / "output.txt").write_text(proc.stdout + proc.stderr, encoding="utf-8")

    fixtures = Path(a.fixtures)
    steps = junit_steps(junit)
    failed = [s for s in steps if s["observed"] in ("failed", "error")]
    manifest = {
        "run_id": run_id,
        "utc": now.isoformat(),
        "bst": now.astimezone(ZoneInfo("Asia/Dhaka")).isoformat(),
        "code_sha": git("rev-parse", "HEAD"),
        "working_tree_dirty": bool(git("status", "--porcelain")),
        "fixtures": {
            "path": str(fixtures.relative_to(ROOT)) if fixtures.is_relative_to(ROOT) else str(fixtures),
            "sha256": sha256_tree(fixtures),
            "seed": a.seed,
        },
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
        "config": {p.name: sha256_tree(p) for p in sorted((ROOT / "config").glob("*.yaml"))},
        "adapters": "config/adapters.yaml (sha above); fixture adapter for this run",
        "command": " ".join(cmd),
        "cwd": str(cwd.relative_to(ROOT)),
        "exit_code": proc.returncode,
        "summary": {
            "steps": len(steps),
            "passed": sum(s["observed"] == "passed" for s in steps),
            "failed": len(failed),
            "skipped": sum(s["observed"] == "skipped" for s in steps),
        },
        "steps": steps,
        "event_ids": [],
        "trace_ids": [],
        "query_ids": [],
        "limitations": a.limitation or ["unit/API/architecture tests on fixtures; no live stack, no event store"],
        "label": a.label,
        "files": sorted(p.name for p in out.iterdir()),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(
        f"{out.relative_to(ROOT)}/manifest.json  exit={proc.returncode}  "
        f"{manifest['summary']['passed']}/{manifest['summary']['steps']} passed"
    )
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
