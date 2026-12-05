"""Part I compact fixture reader (statement App. A.2). The adapter may pick input files; the domain never
sees dataset names, scenario letters or record IDs (AGENTS.md, plan.md D20)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from ops.domain.errors import DomainError
from ops.domain.slo import MetricSample, Request

from ..paths import FIXTURES_DIR
from . import custom

_DATASET = re.compile(r"^(corrected/)?([A-Z])$")
_COLUMNS = ["timestamp", "route", "service", "outcome", "attempt_number", "is_canary", "mesh_rejected", "latency_ms"]


@dataclass(frozen=True)
class Dataset:
    name: str
    window_start: datetime
    window_end: datetime
    requests: list[Request]
    edge_services: frozenset[str]
    doc: dict[str, Any]  # metric_series, log_lines, trace_spans, config_revisions, context: raw, untouched

    @property
    def reading(self) -> str:
        """Corrected (default) or the Part I legacy reading, which must always be labelled as such."""
        if custom.is_custom(self.name):
            return "legacy" if self.doc.get("reading") == "legacy" else "corrected"
        return "corrected" if self.name.startswith("corrected/") else "legacy"

    @property
    def metrics(self) -> list[MetricSample]:
        return [
            MetricSample(m["id"], m["name"], {k: str(v) for k, v in m["labels"].items()}, m.get("value"))
            for m in self.doc.get("metric_series", [])
        ]

    @property
    def data_minutes(self) -> int:
        return int((self.window_end - self.window_start).total_seconds() // 60)


def resolve(name: str, root: Path = FIXTURES_DIR) -> Path:
    if custom.is_custom(name) and (p := custom.path(name)) is not None:
        return p
    m = _DATASET.match(name)
    path = root / (m.group(1) or "") / f"scenario-{m.group(2)}.compact.json" if m else None
    if path is None or not path.exists():
        raise DomainError(
            "NOT_FOUND",
            f"dataset {name!r} not found",
            "Use '<letter>' (Part I reading) or 'corrected/<letter>'; no other dataset is substituted.",
        )
    return path


def load(name: str, root: Path = FIXTURES_DIR) -> Dataset:
    return from_doc(name, json.loads(resolve(name, root).read_text(encoding="utf-8")))


def from_doc(name: str, doc: dict[str, Any]) -> Dataset:
    """An already-parsed compact document (used to validate a custom scenario before it is saved)."""
    ro = doc["request_observations"]
    if ro["columns"] != _COLUMNS:
        raise DomainError("VALIDATION_ERROR", "unexpected compact column order", f"got {ro['columns']}")
    requests = [Request(*row) for row in ro["rows"]]
    edge = frozenset(s["id"] for s in doc["context"]["services"] if s.get("edge_path"))
    return Dataset(
        name,
        datetime.fromisoformat(doc["window"]["start"]),
        datetime.fromisoformat(doc["window"]["end"]),
        requests,
        edge,
        {k: v for k, v in doc.items() if k != "request_observations"},
    )
