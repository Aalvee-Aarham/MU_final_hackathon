"""Fault Reasoning adapter (scenario R, statement §20): replays canned raw model outputs from
`fixtures/agentic/llm-faults.json` in order. Only the `raw` text (and the entry ID for the trajectory) is read; the
organizer's `expected_guardrail` label is never read at runtime. The outputs go through the production validator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .. import ReasoningUnavailable


class FaultReasoning:
    name = "fault"

    def __init__(self, path: Path) -> None:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        self._outputs = [(str(o.get("id", i)), o["raw"]) for i, o in enumerate(doc["outputs"])]
        self._next = 0
        self.last_meta: dict[str, Any] = {}

    def step(self, context: dict[str, Any]) -> str:
        if self._next >= len(self._outputs):
            raise ReasoningUnavailable(f"fault replay exhausted after {len(self._outputs)} outputs")
        fid, raw = self._outputs[self._next]
        self._next += 1
        self.last_meta = {
            "adapter": "fault",
            "ai": False,
            "fault_id": fid,
            "tokens": None,
            "label": "fault replay (scenario R), not an AI demonstration",
        }
        return raw

    def reset(self) -> None:
        self._next = 0
