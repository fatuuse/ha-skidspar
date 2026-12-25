"""Tests for the config flow and the options flow."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from unittest.mock import MagicMock

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.skidspar.api import SkidsparConnectionError, SkidsparNotFoundError
from custom_components.skidspar.const import DOMAIN
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import FACILITY_PATH, read_fixture

Setup = Callable[[MockConfigEntry], Awaitable[None]]
URL = f"https://www.skidspar.se{FACILITY_PATH}"


async def _start(hass: HomeAssistant) -> str:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return str(result["flow_id"])


async def test_search_then_choose_facility_and_trails(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    """Search, pick a hit, pick trails: an entry is created with the defaults."""
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(flow_id, {"query": "test"})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "facility"

    result = await hass.config_entries.flow.async_configure(
        flow_id, {"facility": "/stockholm/nacka/testgarden"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "trails"

    result = await hass.config_entries.flow.async_configure(flow_id, {"trails": ["101", "102"]})
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Testgården"
    assert result["data"]["facility_path"] == "/stockholm/nacka/testgarden"
    assert result["options"]["trails"] == ["101", "102"]
    assert result["options"]["scan_interval"] == 360
    assert result["options"]["active_start"] == 6
    assert result["options"]["active_end"] == 22


async def test_facility_url_skips_the_search(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """A pasted link goes straight to the trail step."""
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(flow_id, {"query": URL})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "trails"
    mock_client.async_search.assert_not_awaited()


async def test_invalid_url_shows_an_error(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """A link that is not a facility page is rejected."""
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {"query": "https://www.skidspar.se/"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"query": "invalid_url"}


async def test_search_without_hits_shows_an_error(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    """No hits gives a form error, not a crash."""
    mock_client.async_search.return_value = read_fixture("search_empty.html")
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(flow_id, {"query": "finns inte"})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "no_results"}


async def test_short_search_text_is_rejected(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """One letter is too little to search for."""
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(flow_id, {"query": "a"})

    assert result["errors"] == {"base": "query_too_short"}
    mock_client.async_search.assert_not_awaited()


async def test_unknown_facility_shows_an_error(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """A facility that 404s gives a clear form error."""
    mock_client.async_get_facility_data.side_effect = SkidsparNotFoundError("404")
    mock_client.async_get_facility.side_effect = SkidsparNotFoundError("404")
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(flow_id, {"query": URL})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "not_found"}


async def test_facility_can_only_be_added_once(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry
) -> None:
    """The same facility twice is aborted."""
    mock_entry.add_to_hass(hass)
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(flow_id, {"query": URL})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_no_trail_selected_shows_an_error(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    """At least one trail must be chosen."""
    flow_id = await _start(hass)
    await hass.config_entries.flow.async_configure(flow_id, {"query": URL})

    result = await hass.config_entries.flow.async_configure(flow_id, {"trails": []})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"trails": "no_trails_selected"}


async def test_options_are_saved_with_the_interval_in_minutes(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """The slider is in hours; the entry stores minutes."""
    await setup_entry(mock_entry)

    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "settings"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"trails": ["101"], "scan_interval": 2, "active_start": 7, "active_end": 20},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_entry.options["scan_interval"] == 120
    assert mock_entry.options["trails"] == ["101"]
    assert mock_entry.options["active_start"] == 7
    assert mock_entry.options["active_end"] == 20
    assert mock_entry.state is ConfigEntryState.LOADED


async def test_options_reject_the_same_start_and_end_hour(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """Start and end must differ; an end before the start runs over midnight."""
    await setup_entry(mock_entry)
    result = await hass.config_entries.options.async_init(mock_entry.entry_id)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"trails": ["101"], "scan_interval": 1, "active_start": 7, "active_end": 7},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"active_end": "invalid_hours"}


async def test_options_accept_a_window_over_midnight(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """An end hour before the start hour is saved as a window over midnight."""
    await setup_entry(mock_entry)
    result = await hass.config_entries.options.async_init(mock_entry.entry_id)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"trails": ["101"], "scan_interval": 2, "active_start": 22, "active_end": 6},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_entry.options["active_start"] == 22
    assert mock_entry.options["active_end"] == 6


async def test_options_work_while_the_site_is_down(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """The settings use the loaded data, so they open even when skidspar.se is down."""
    await setup_entry(mock_entry)
    mock_client.async_get_facility_data.side_effect = SkidsparConnectionError("down")
    mock_client.async_get_facility.side_effect = SkidsparConnectionError("down")

    result = await hass.config_entries.options.async_init(mock_entry.entry_id)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "settings"
