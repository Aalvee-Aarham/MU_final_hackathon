from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta


class FixedClock:
    """A clock that only moves when told to (tests, deterministic replays)."""

    def __init__(self, at: datetime) -> None:
        if at.tzinfo is None:
            raise ValueError("FixedClock needs an aware datetime")
        self._at = at

    def now(self) -> datetime:
        return self._at

    def advance(self, **delta: float) -> None:
        self._at += timedelta(**delta)


class ReplayClock:
    """Replay time = anchor + (wall elapsed × speed). speed > 1 accelerates a replay; it never claims wall time."""

    def __init__(
        self, anchor: datetime, speed: float = 1.0, wall: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        if anchor.tzinfo is None or speed <= 0:
            raise ValueError("ReplayClock needs an aware anchor and a positive speed")
        self._anchor, self._speed, self._wall = anchor, speed, wall
        self._started = wall()

    def now(self) -> datetime:
        return self._anchor + (self._wall() - self._started) * self._speed
