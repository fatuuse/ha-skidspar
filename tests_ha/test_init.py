"""Tests for setting up and unloading the integration."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from unittest.mock import MagicMock

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.skidspar.api import SkidsparConnectionError, SkidsparNotFoundError
from custom_components.skidspar.const import CONF_TRAILS, DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir

Setup = Callable[[MockConfigEntry], Awaitable[None]]

FACILITY_IDENT = "stockholm_varmdo_ingaro-golfbana"


async def test_setup_and_unload(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """The entry loads with one request and unloads cleanly."""
    await setup_entry(mock_entry)

    assert mock_entry.state is ConfigEntryState.LOADED
    assert mock_entry.runtime_data.data.facility.name == "Testgården"
    assert mock_client.async_get_facility_data.await_count == 1

    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_entry.state is ConfigEntryState.NOT_LOADED


async def test_entities_are_created(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """One button, one facility event and one event per selected trail exist."""
    await setup_entry(mock_entry)

    entries = er.async_entries_for_config_entry(er.async_get(hass), mock_entry.entry_id)
    domains = [entry.domain for entry in entries]
    assert domains.count("button") == 1
    assert domains.count("event") == 3
    assert domains.count("sensor") > 0


async def test_connection_error_retries_setup(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """A site that cannot be reached makes Home Assistant retry the setup."""
    mock_client.async_get_facility_data.side_effect = SkidsparConnectionError("down")
    mock_client.async_get_facility.side_effect = SkidsparConnectionError("down")

    await setup_entry(mock_entry)

    assert mock_entry.state is ConfigEntryState.SETUP_RETRY


async def test_missing_facility_creates_a_repair(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """A 404 stops at once (no fallbacks) and raises the repair issue."""
    mock_client.async_get_facility_data.side_effect = SkidsparNotFoundError("404")

    await setup_entry(mock_entry)

    assert mock_entry.state is ConfigEntryState.SETUP_RETRY
    assert mock_client.async_get_facility_data.await_count == 1
    mock_client.async_get_facility.assert_not_awaited()
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"facility_not_found_{mock_entry.entry_id}")
    assert issue is not None


async def test_unknown_selected_trail_creates_a_repair(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """A selected trail that is gone from the site raises a repair issue."""
    mock_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_entry, options={**mock_entry.options, CONF_TRAILS: ["101", "999"]}
    )

    await setup_entry(mock_entry)

    assert mock_entry.state is ConfigEntryState.LOADED
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"trails_removed_{mock_entry.entry_id}")
    assert issue is not None


async def test_trail_entities_are_on_the_facility_device(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """The facility is the only device; each followed trail has its entities on it."""
    await setup_entry(mock_entry)

    devices = dr.async_get(hass)
    entry_devices = dr.async_entries_for_config_entry(devices, mock_entry.entry_id)
    assert len(entry_devices) == 1
    facility = entry_devices[0]
    assert (DOMAIN, FACILITY_IDENT) in facility.identifiers

    entities = er.async_get(hass)
    for trail_id in ("101", "102"):
        for key in ("last_groomed", "rating"):
            entity_id = entities.async_get_entity_id("sensor", DOMAIN, f"trail_{trail_id}_{key}")
            assert entity_id is not None
            assert entities.async_get(entity_id).device_id == facility.id
        assert entities.async_get_entity_id("event", DOMAIN, f"trail_{trail_id}_trail_update")


async def test_old_trail_devices_and_entities_are_removed(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """Trail devices from earlier versions go; their entities that still exist move."""
    mock_entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    entities = er.async_get(hass)
    old_device = devices.async_get_or_create(
        config_entry_id=mock_entry.entry_id, identifiers={(DOMAIN, "trail_101")}
    )
    kept = entities.async_get_or_create(
        "sensor",
        DOMAIN,
        "trail_101_last_groomed",
        config_entry=mock_entry,
        device_id=old_device.id,
    )
    gone_kind = entities.async_get_or_create(
        "sensor",
        DOMAIN,
        "trail_101_classic_quality",
        config_entry=mock_entry,
        device_id=old_device.id,
    )
    gone_trail = entities.async_get_or_create(
        "sensor", DOMAIN, "trail_999_last_groomed", config_entry=mock_entry
    )

    await setup_entry(mock_entry)

    assert devices.async_get_device(identifiers={(DOMAIN, "trail_101")}) is None
    assert entities.async_get(gone_kind.entity_id) is None
    assert entities.async_get(gone_trail.entity_id) is None
    moved = entities.async_get(kept.entity_id)
    assert moved is not None
    facility = devices.async_get_device(identifiers={(DOMAIN, FACILITY_IDENT)})
    assert facility is not None
    assert moved.device_id == facility.id
