"""Repository paths, overridable by env (e.g. CHABAGAN_FIXTURES for a re-seeded fixture set)."""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
CONFIG_DIR = Path(os.environ.get("CHABAGAN_CONFIG", REPO_ROOT / "config"))
FIXTURES_DIR = Path(os.environ.get("CHABAGAN_FIXTURES", REPO_ROOT / "reference" / "official" / "fixtures"))
