"""Runtime settings at the boundary. `.env` is read (never printed or logged) so keys stay server-side only."""

from __future__ import annotations

import os
from pathlib import Path

from .paths import REPO_ROOT


def load_dotenv(path: Path | None = None, *, override: bool = False) -> list[str]:
    """Load KEY=VALUE lines into os.environ. Returns the key names loaded (never the values)."""
    p = path or REPO_ROOT / ".env"
    if os.environ.get("CHABAGAN_NO_DOTENV") == "1" or not p.exists():  # tests never read the demo .env
        return []
    loaded = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.split(" #", 1)[0].strip().strip('"').strip("'")
        if override or key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded
