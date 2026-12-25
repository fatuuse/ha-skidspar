"""Tests for request pacing and rate-limit pauses."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

from custom_components.skidspar.const import RATE_LIMIT_DEFAULT_S, RATE_LIMIT_MAX_S
from custom_components.skidspar.ratelimit import Throttle, parse_retry_after

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, RATE_LIMIT_DEFAULT_S),
        ("", RATE_LIMIT_DEFAULT_S),
        ("soon", RATE_LIMIT_DEFAULT_S),
        ("120", 120),
        ("5", 60),
        ("999999", RATE_LIMIT_MAX_S),
        ("Fri, 25 Dec 2026 12:30:00 GMT", 1800),
        ("Fri, 25 Dec 2026 11:00:00 GMT", 60),
    ],
)
def test_parse_retry_after(value: str | None, expected: float) -> None:
    """Seconds or an HTTP date; missing gives the default; kept within 60 s and the cap."""
    assert parse_retry_after(value, NOW) == expected


class _Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_pause_counts_down() -> None:
    """A pause holds for its length and never shortens an earlier, longer one."""
    clock = _Clock()
    throttle = Throttle(clock=clock)
    assert throttle.paused_for() == 0
    throttle.pause(300)
    throttle.pause(60)
    clock.now += 100
    assert throttle.paused_for() == 200
    clock.now += 300
    assert throttle.paused_for() == 0


def test_requests_are_kept_apart(monkeypatch: pytest.MonkeyPatch) -> None:
    """The second request waits out the minimum interval; a late one does not wait."""
    clock = _Clock()
    slept: list[float] = []

    async def fake_sleep(delay: float) -> None:
        slept.append(delay)
        clock.now += delay

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    throttle = Throttle(min_interval=3.0, clock=clock)

    async def run() -> None:
        await throttle.wait_turn()
        clock.now += 1
        await throttle.wait_turn()
        clock.now += 10
        await throttle.wait_turn()

    asyncio.run(run())
    assert slept == [2.0]
