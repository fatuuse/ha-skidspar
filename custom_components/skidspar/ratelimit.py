"""Request pacing and rate-limit pauses shared by every Skidspår request.

Pure asyncio, no Home Assistant imports, so it can be tested on its own.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
import time

from .const import MIN_REQUEST_INTERVAL_S, RATE_LIMIT_DEFAULT_S, RATE_LIMIT_MAX_S


def parse_retry_after(value: str | None, now: datetime | None = None) -> float:
    """Return the pause in seconds asked for by a ``Retry-After`` header.

    The header holds either seconds or an HTTP date. A missing or unreadable
    value gives the default pause; the result is kept between 60 s and the cap.
    """
    seconds: float = RATE_LIMIT_DEFAULT_S
    if value:
        value = value.strip()
        if value.isdigit():
            seconds = float(value)
        else:
            try:
                when = parsedate_to_datetime(value)
            except (TypeError, ValueError, IndexError):
                pass
            else:
                if when.tzinfo is None:
                    when = when.replace(tzinfo=UTC)
                seconds = (when - (now or datetime.now(UTC))).total_seconds()
    return min(max(seconds, 60.0), float(RATE_LIMIT_MAX_S))


class Throttle:
    """Keep requests apart and hold them back while the site asks for a pause."""

    def __init__(
        self,
        min_interval: float = MIN_REQUEST_INTERVAL_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize the throttle."""
        self._min_interval = min_interval
        self._clock = clock
        self._lock = asyncio.Lock()
        self._next_request = 0.0
        self._paused_until = 0.0

    def paused_for(self) -> float:
        """Return how many seconds remain of a rate-limit pause (0 when none)."""
        return max(self._paused_until - self._clock(), 0.0)

    def pause(self, seconds: float) -> None:
        """Hold back every request for ``seconds``."""
        self._paused_until = max(self._paused_until, self._clock() + seconds)

    async def wait_turn(self) -> None:
        """Wait until the next request may be sent, then claim the slot."""
        async with self._lock:
            delay = self._next_request - self._clock()
            if delay > 0:
                await asyncio.sleep(delay)
            self._next_request = self._clock() + self._min_interval
