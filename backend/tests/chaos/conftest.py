"""Chaos suite support (stream 3B §12). Every drill writes artifacts/evidence/chaos-<name>/manifest.json with UTC and
BST times, code SHA, fixture SHA-256, seed, versions, adapters, steps, expected vs observed, the command, event ids,
limitations and a D23 label. Drills that need the running stack (two APIs + LB + Collector) are skipped unless
CHAOS_STACK=1, and their skip reason says BLOCKED with the recovery command."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from ops.adapters.paths import FIXTURES_DIR, REPO_ROOT

EVIDENCE = Path(os.environ.get("EVIDENCE_DIR", REPO_ROOT / "artifacts" / "evidence"))
STACK = os.environ.get("CHAOS_STACK") == "1"
LB_URL = os.environ.get("LB_URL", "http://127.0.0.1:8080")
STACK_BLOCKED = (
    "BLOCKED: needs the running stack (PostgreSQL, api-1/api-2, Traefik, Collector). Recover with "
    "scripts/stack-up.sh, then CHAOS_STACK=1 uv run pytest tests/chaos -q"
)


def _sha() -> str:
    out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "backend/src"], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()
    return out.stdout.strip() + ("+uncommitted" if dirty else "")


class Manifest:
    def __init__(self, name: str) -> None:
        self.name = name
        self.steps: list[str] = []
        self.observed: dict = {}
        self.expected: dict = {}
        self.event_ids: list[str] = []
        self.adapters: dict = {}
        self.limitations: list[str] = []
        self.label = "simulated"
        self.fixture: str | None = None

    def step(self, text: str) -> None:
        self.steps.append(text)

    def write(self, outcome: str) -> Path:
        now = datetime.now(UTC)
        fixture_sha = None
        if self.fixture:
            path = FIXTURES_DIR / f"{self.fixture.replace('corrected/', 'corrected/scenario-')}.compact.json"
            fixture_sha = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
        body = {
            "drill": self.name,
            "utc": now.isoformat(),
            "bst": now.astimezone(ZoneInfo("Asia/Dhaka")).isoformat(),
            "code_sha": _sha(),
            "fixture": self.fixture,
            "fixture_sha256": fixture_sha,
            "seed": 7,
            "versions": {
                "python": platform.python_version(),
                **{p: metadata.version(p) for p in ("fastapi", "psycopg", "opentelemetry-sdk")},
            },
            "adapters": self.adapters,
            "steps": self.steps,
            "expected": self.expected,
            "observed": self.observed,
            "command": f"uv run pytest {' '.join(sys.argv[1:]) or 'tests/chaos'}",
            "pytest_outcome": outcome,
            "event_ids": self.event_ids,
            "limitations": self.limitations,
            "d23_label": self.label,
        }
        out = EVIDENCE / f"chaos-{self.name}" / "manifest.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(body, indent=2, default=str) + "\n", encoding="utf-8")
        return out


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when == "call":
        item.chaos_outcome = report.outcome


@pytest.fixture
def manifest(request):
    m = Manifest(request.node.name.removeprefix("test_"))
    yield m
    m.write(getattr(request.node, "chaos_outcome", "error"))
