"""Tests for the coordinator: events, repairs and the refresh button."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta
from unittest.mock import MagicMock

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.skidspar.api import SkidsparConnectionError, SkidsparNotFoundError
from custom_components.skidspar.const import DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er, issue_registry as ir

from .conftest import read_fixture

Setup = Callable[[MockConfigEntry], Awaitable[None]]


async def test_first_refresh_sends_no_events(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_entry: MockConfigEntry,
    setup_entry: Setup,
    bus_events: list[dict[str, object]],
) -> None:
    """A restart must never notify about what was already there."""
    await setup_entry(mock_entry)
    await hass.async_block_till_done()

    assert bus_events == []


async def test_changes_send_bus_events(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_entry: MockConfigEntry,
    setup_entry: Setup,
    bus_events: list[dict[str, object]],
) -> None:
    """A new report and a groomed trail are sent as ``skidspar_update``."""
    mock_client.async_get_facility_data.return_value = read_fixture("facility_quiet.data")
    await setup_entry(mock_entry)
    assert bus_events == []

    mock_client.async_get_facility_data.return_value = read_fixture("facility_groomed.data")
    await mock_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    by_change = {event["change"]: event for event in bus_events}
    assert "new_report" in by_change
    assert by_change["new_report"]["facility_path"] == "/stockholm/varmdo/ingaro-golfbana"
    assert by_change["new_report"]["trail_id"] is None
    groomed = [event for event in bus_events if event["change"] == "groomed"]
    assert any(event["trail_id"] == 101 for event in groomed)
    assert all("author" not in event for event in bus_events)


async def test_repair_is_removed_when_the_facility_is_back(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """The repair issue follows the state of the site."""
    await setup_entry(mock_entry)
    coordinator = mock_entry.runtime_data
    issue_id = f"facility_not_found_{mock_entry.entry_id}"

    mock_client.async_get_facility_data.side_effect = SkidsparNotFoundError("404")
    await coordinator.async_refresh()
    assert coordinator.last_update_success is False
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None

    mock_client.async_get_facility_data.side_effect = None
    await coordinator.async_refresh()
    assert coordinator.last_update_success is True
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


def _press_button(hass: HomeAssistant, entry: MockConfigEntry) -> Awaitable[object]:
    registry = er.async_get(hass)
    buttons = [
        e
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        if e.domain == "button"
    ]
    assert len(buttons) == 1
    return hass.services.async_call(
        "button", "press", {"entity_id": buttons[0].entity_id}, blocking=True
    )


async def test_refresh_button_is_rate_limited(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_entry: MockConfigEntry,
    setup_entry: Setup,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A press right after a fetch is ignored; a later one fetches again."""
    freezer.move_to("2026-12-07 10:00:00+00:00")
    await setup_entry(mock_entry)
    assert mock_client.async_get_facility_data.await_count == 1

    await _press_button(hass, mock_entry)
    assert mock_client.async_get_facility_data.await_count == 1

    freezer.tick(timedelta(seconds=31))
    await _press_button(hass, mock_entry)
    assert mock_client.async_get_facility_data.await_count == 2


async def test_refresh_button_reports_a_failure(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_entry: MockConfigEntry,
    setup_entry: Setup,
    freezer: FrozenDateTimeFactory,
) -> None:
    """When the site cannot be reached the press fails with a clear error."""
    freezer.move_to("2026-12-07 10:00:00+00:00")
    await setup_entry(mock_entry)

    mock_client.async_get_facility_data.side_effect = SkidsparConnectionError("down")
    mock_client.async_get_facility.side_effect = SkidsparConnectionError("down")
    freezer.tick(timedelta(seconds=31))

    with pytest.raises(HomeAssistantError):
        await _press_button(hass, mock_entry)
