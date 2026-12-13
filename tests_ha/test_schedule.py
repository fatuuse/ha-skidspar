"""Tests for the quarter-hour schedule (active hours, interval, unload)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from unittest.mock import MagicMock

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.core import HomeAssistant

Setup = Callable[[MockConfigEntry], Awaitable[None]]

# 2026-12-07 is one day after the activity in the fixture, so the facility is
# neither quiet nor dormant. Stockholm is UTC+1 in December.
START = "2026-12-07 04:50:00+00:00"


async def _tick(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, hour: int, minute: int
) -> None:
    moment = datetime(2026, 12, 7, hour, minute, tzinfo=UTC)
    freezer.move_to(moment)
    async_fire_time_changed(hass, moment)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_tick_at_the_start_hour_refreshes(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_entry: MockConfigEntry,
    setup_entry: Setup,
    freezer: FrozenDateTimeFactory,
) -> None:
    """06:00 local time (05:00 UTC) is the first refresh of the day."""
    freezer.move_to(START)
    await setup_entry(mock_entry)
    assert mock_client.async_get_facility_data.await_count == 1

    await _tick(hass, freezer, 5, 0)

    assert mock_client.async_get_facility_data.await_count == 2


async def test_tick_between_intervals_is_skipped(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_entry: MockConfigEntry,
    setup_entry: Setup,
    freezer: FrozenDateTimeFactory,
) -> None:
    """With an hourly interval 06:15 does nothing."""
    freezer.move_to(START)
    await setup_entry(mock_entry)

    await _tick(hass, freezer, 5, 15)

    assert mock_client.async_get_facility_data.await_count == 1


async def test_tick_outside_the_active_hours_is_skipped(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_entry: MockConfigEntry,
    setup_entry: Setup,
    freezer: FrozenDateTimeFactory,
) -> None:
    """23:00 local time (22:00 UTC) is after the active window."""
    freezer.move_to(START)
    await setup_entry(mock_entry)

    await _tick(hass, freezer, 22, 0)

    assert mock_client.async_get_facility_data.await_count == 1


async def test_unload_stops_the_schedule(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_entry: MockConfigEntry,
    setup_entry: Setup,
    freezer: FrozenDateTimeFactory,
) -> None:
    """After the entry is unloaded no tick fetches anything."""
    freezer.move_to(START)
    await setup_entry(mock_entry)
    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    await hass.async_block_till_done()

    await _tick(hass, freezer, 5, 0)

    assert mock_client.async_get_facility_data.await_count == 1
