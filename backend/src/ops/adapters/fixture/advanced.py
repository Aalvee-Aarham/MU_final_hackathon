"""Part II advanced fixture reader (72 h cumulative counters). Picks the file; the domain sees only Series."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from ops.domain.counters import Series
from ops.domain.errors import DomainError

from ..paths import FIXTURES_DIR
from . import custom

_NAME = re.compile(r"^advanced/(?:([A-Z])|variants/([a-z0-9-]+))$")


@dataclass(frozen=True)
class Dataset:
    name: str
    window_start: datetime
    window_end: datetime
    step_seconds: int
    series: list[Series]
    doc: dict[str, Any]  # context, otlp, change_events, notes: raw, untouched


def resolve(name: str, root: Path = FIXTURES_DIR) -> Path:
    if custom.is_custom(name) and (p := custom.path(name)) is not None:
        return p
    m = _NAME.match(name)
    path = None
    if m:
        path = root / "advanced" / (f"scenario-{m.group(1)}.json" if m.group(1) else f"variants/{m.group(2)}.json")
    if path is None or not path.exists():
        raise DomainError(
            "NOT_FOUND",
            f"dataset {name!r} not found",
            "Use 'advanced/<letter>' or 'advanced/variants/<name>'; no other dataset is substituted.",
        )
    return path


def load(name: str, root: Path = FIXTURES_DIR) -> Dataset:
    return from_doc(name, json.loads(resolve(name, root).read_text(encoding="utf-8")))


def from_doc(name: str, doc: dict[str, Any]) -> Dataset:
    """An already-parsed Part II document (used to validate a custom scenario before it is saved)."""
    w = doc["window"]
    series = [
        Series(c["name"], {k: str(v) for k, v in c["labels"].items()}, c["values"], c.get("type", "counter"))
        for c in doc.get("counters", [])
    ]
    return Dataset(
        name,
        datetime.fromisoformat(w["start"]),
        datetime.fromisoformat(w["end"]),
        int(w.get("step_seconds", 60)),
        series,
        {k: v for k, v in doc.items() if k != "counters"},
    )
