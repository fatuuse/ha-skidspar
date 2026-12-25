"""Tests for the coordinator: events, repairs and the refresh button."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta
from unittest.mock import MagicMock

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.skidspar.api import (
    SkidsparConnectionError,
    SkidsparNotFoundError,
    SkidsparRateLimitedError,
)
from custom_components.skidspar.const import DOMAIN
from custom_components.skidspar.shared import get_throttle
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


async def test_rate_limit_fails_without_more_requests_or_repairs(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_entry: MockConfigEntry,
    setup_entry: Setup,
    freezer: FrozenDateTimeFactory,
) -> None:
    """HTTP 429: no fallback requests, no repair issue, and ticks wait for the pause."""
    freezer.move_to("2026-12-07 10:00:00+00:00")
    await setup_entry(mock_entry)
    coordinator = mock_entry.runtime_data

    mock_client.async_get_facility_data.reset_mock()
    mock_client.async_get_facility_data.side_effect = SkidsparRateLimitedError(900)
    await coordinator.async_refresh()

    assert coordinator.last_update_success is False
    assert mock_client.async_get_facility_data.await_count == 1
    mock_client.async_get_facility.assert_not_awaited()
    assert not [i for i in ir.async_get(hass).issues.values() if i.domain == DOMAIN]

    get_throttle(hass).pause(4 * 3600)
    mock_client.async_get_facility_data.reset_mock()
    freezer.move_to("2026-12-07 11:00:00+00:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    mock_client.async_get_facility_data.assert_not_awaited()


async def test_new_trail_on_the_page_creates_a_notice(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """A trail added by the facility since the user chose trails is announced."""
    mock_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_entry, options={**mock_entry.options, "known_trails": ["101", "102"]}
    )
    await setup_entry(mock_entry)

    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"new_trails_{mock_entry.entry_id}")
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.WARNING
    assert "Gröna spåret" in issue.translation_placeholders["trails"]


async def test_entries_without_known_trails_get_a_baseline(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """Older entries take the trails on the page as known, with no notice."""
    await setup_entry(mock_entry)

    assert sorted(mock_entry.options["known_trails"]) == ["101", "102", "103"]
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"new_trails_{mock_entry.entry_id}") is None
