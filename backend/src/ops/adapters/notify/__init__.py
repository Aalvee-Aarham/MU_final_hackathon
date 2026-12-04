"""Local notification inbox (Notification port). Publishing is idempotent on its key (`notifications` primary key),
so a retried worker step or two racing API watchdogs never notify twice. No external channel is called: the demo
target is synthetic and local (AGENTS.md)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ops.domain.ports import Clock, TransactionalStore


class StoreInbox:
    def __init__(self, store: TransactionalStore, clock: Clock, channel: str = "ops-inbox") -> None:
        self.store, self.clock, self.channel = store, clock, channel

    def publish(self, event: Mapping[str, Any], idempotency_key: str) -> None:
        with self.store.transaction() as tx:
            tx.notify(idempotency_key, self.channel, dict(event), self.clock.now())
