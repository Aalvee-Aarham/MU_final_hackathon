"""Repository paths, overridable by env (e.g. CHABAGAN_FIXTURES for a re-seeded fixture set)."""

from __future__ import annotations

import os
import re
from pathlib import Path

from ops.domain.errors import DomainError

REPO_ROOT = Path(__file__).resolve().parents[4]
CONFIG_DIR = Path(os.environ.get("CHABAGAN_CONFIG", REPO_ROOT / "config"))
FIXTURES_DIR = Path(os.environ.get("CHABAGAN_FIXTURES", REPO_ROOT / "reference" / "official" / "fixtures"))
RUNTIME_DIR = REPO_ROOT / "runtime"
EVIDENCE_DIR = REPO_ROOT / "artifacts" / "evidence"

_SEED = re.compile(r"^seed(\d{1,9})$")


def fixture_root(fixture_set: str = "official") -> Path:
    """'official' (pinned organizer fixtures) or 'seed<N>' (written by scripts/reseed.py). Nothing else resolves."""
    if fixture_set == "official":
        return FIXTURES_DIR
    if _SEED.match(fixture_set) and (p := RUNTIME_DIR / f"fixtures-{fixture_set}").is_dir():
        return p
    raise DomainError(
        "NOT_FOUND",
        f"fixture set {fixture_set!r} not found",
        "Use 'official' or 'seed<N>' after running: uv run python ../scripts/reseed.py --seed N",
    )


def fixture_sets() -> list[str]:
    seeds = sorted(p.name.removeprefix("fixtures-") for p in RUNTIME_DIR.glob("fixtures-seed*") if p.is_dir())
    return ["official", *seeds]
