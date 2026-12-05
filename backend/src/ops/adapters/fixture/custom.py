"""Team-authored scenarios (`custom/<slug>`): stored next to the re-seeded fixture sets under runtime/, never inside
the pinned organizer fixtures. A scenario is a full fixture document in either organizer format (Part I compact or
Part II counters); its format is read from its content, not its name. Like every fixture, its text is untrusted data:
log lines and commit messages reach the model only inside <untrusted> blocks.

Only this adapter (and the entrypoint that saves) knows the names; the domain never sees them (AGENTS.md)."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ops.domain.errors import DomainError

from ..paths import RUNTIME_DIR

NAME = re.compile(r"^custom/([a-z0-9][a-z0-9-]{1,40})$")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
MAX_BYTES = 8 * 1024 * 1024
PART1_KEYS = ("window", "context", "request_observations")
PART2_KEYS = ("window", "context", "counters")


def root() -> Path:
    return Path(os.environ.get("CHABAGAN_SCENARIOS", RUNTIME_DIR / "scenarios"))


def is_custom(name: str) -> bool:
    return bool(NAME.match(name or ""))


def path(name: str) -> Path | None:
    m = NAME.match(name or "")
    p = root() / f"{m.group(1)}.json" if m else None
    return p if p is not None and p.exists() else None


def kind_of(doc: dict[str, Any]) -> str:
    """'part1' (request rows) or 'part2' (72 h counters); anything else is not a scenario."""
    if all(k in doc for k in PART1_KEYS):
        return "part1"
    if all(k in doc for k in PART2_KEYS):
        return "part2"
    raise DomainError(
        "VALIDATION_ERROR",
        "not a scenario document",
        f"Part I needs {', '.join(PART1_KEYS)}; Part II needs {', '.join(PART2_KEYS)}.",
    )


def read(name: str) -> dict[str, Any]:
    p = path(name)
    if p is None:
        raise DomainError("NOT_FOUND", f"scenario {name!r} not found", "Custom scenarios are named custom/<slug>.")
    return json.loads(p.read_text(encoding="utf-8"))


def kind(name: str) -> str:
    return kind_of(read(name))


def reading(name: str) -> str:
    """Part I reading of a custom scenario: its own label, corrected unless it says legacy."""
    return "legacy" if read(name).get("reading") == "legacy" else "corrected"


def listing() -> list[dict[str, Any]]:
    out = []
    for p in sorted(root().glob("*.json")):
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
            meta = doc.get("custom") or {}
            out.append(
                {
                    "name": f"custom/{p.stem}",
                    "title": str(doc.get("title") or ""),
                    "kind": kind_of(doc),
                    "description": meta.get("description"),
                    "base": meta.get("base"),
                    "created_by": meta.get("created_by"),
                    "created_at": meta.get("created_at"),
                }
            )
        except (OSError, ValueError, DomainError) as exc:
            out.append({"name": f"custom/{p.stem}", "title": "", "kind": "invalid", "error": str(exc)[:200]})
    return out


def write(slug: str, doc: dict[str, Any], *, author: str, base: str | None, description: str | None) -> Path:
    """Atomic write (temp file + replace), so a reader never sees half a scenario."""
    if not SLUG.match(slug):
        raise DomainError("VALIDATION_ERROR", f"bad scenario name {slug!r}", "a-z, 0-9 and -, 2 to 41 characters.")
    doc = {
        **doc,
        "custom": {
            "description": description,
            "base": base,
            "created_by": author,
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        },
    }
    raw = json.dumps(doc, separators=(",", ":")).encode()
    if len(raw) > MAX_BYTES:
        raise DomainError("VALIDATION_ERROR", f"scenario larger than {MAX_BYTES // 1024 // 1024} MB")
    root().mkdir(parents=True, exist_ok=True)
    final, tmp = root() / f"{slug}.json", root() / f".{slug}.json.tmp"
    tmp.write_bytes(raw)
    tmp.replace(final)
    return final


def delete(name: str) -> None:
    p = path(name)
    if p is None:
        raise DomainError("NOT_FOUND", f"scenario {name!r} not found")
    p.unlink()
