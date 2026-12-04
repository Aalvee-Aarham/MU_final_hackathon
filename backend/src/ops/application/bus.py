"""Observer / domain events (plan.md §5.3). Subscribers react after a commit; no stage calls the UI.

Projections are NOT updated here: they commit in the same transaction as the events (D13). The bus is for post-commit
reactions such as notifications. A failing subscriber is isolated and reported, never allowed to undo a commit.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any

log = logging.getLogger("ops.bus")
Subscriber = Callable[[Mapping[str, Any]], None]


class EventBus:
    def __init__(self) -> None:
        self._subs: list[tuple[frozenset[str] | None, Subscriber]] = []
        self.failures: list[tuple[str, str]] = []

    def subscribe(self, fn: Subscriber, types: Sequence[str] | None = None) -> None:
        self._subs.append((frozenset(types) if types else None, fn))

    def publish(self, events: Sequence[Mapping[str, Any]]) -> None:
        for e in events:
            for types, fn in self._subs:
                if types is not None and e["type"] not in types:
                    continue
                try:
                    fn(e)
                except Exception as exc:  # isolation: a subscriber must not break the command that committed
                    self.failures.append((e.get("event_id", "?"), repr(exc)))
                    log.exception("subscriber failed for event %s", e.get("event_id"))
