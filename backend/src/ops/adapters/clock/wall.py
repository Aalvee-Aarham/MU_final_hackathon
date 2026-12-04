from __future__ import annotations

from datetime import UTC, datetime


class WallClock:
    """Real UTC time. Commands measure elapsed time with it; decisions add that to the incident's decision time."""

    def now(self) -> datetime:
        return datetime.now(UTC)
