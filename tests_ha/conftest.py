"""Fixtures for the Home Assistant tests. No test reaches the internet."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Generator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.skidspar.api import SkidsparError
from custom_components.skidspar.const import (
    CONF_ACTIVE_END,
    CONF_ACTIVE_START,
    CONF_FACILITY_NAME,
    CONF_FACILITY_PATH,
    CONF_SCAN_INTERVAL,
    CONF_TRAILS,
    DOMAIN,
    EVENT_BUS_UPDATE,
)
from homeassistant.core import Event, HomeAssistant, callback

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
FACILITY_PATH = "/stockholm/varmdo/ingaro-golfbana"
FACILITY_NAME = "Testgården"


def read_fixture(name: str) -> str:
    """Return the text of a fixture shared with the unit tests."""
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration from custom_components."""


@pytest.fixture
def mock_client() -> Generator[MagicMock]:
    """Replace the HTTP client with fixture data."""
    client = MagicMock()
    client.url.side_effect = lambda path: f"https://www.skidspar.se{path}"
    client.async_get_facility_data = AsyncMock(return_value=read_fixture("facility_groomed.data"))
    client.async_get_facility = AsyncMock(return_value=read_fixture("facility_groomed.html"))
    client.async_search_data = AsyncMock(side_effect=SkidsparError("no .data in the tests"))
    client.async_search = AsyncMock(return_value=read_fixture("search.html"))
    with (
        patch("custom_components.skidspar.SkidsparClient", return_value=client),
        patch("custom_components.skidspar.config_flow.SkidsparClient", return_value=client),
    ):
        yield client


@pytest.fixture
def mock_entry() -> MockConfigEntry:
    """Return a config entry for one facility with two selected trails."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=FACILITY_NAME,
        unique_id=FACILITY_PATH,
        data={CONF_FACILITY_PATH: FACILITY_PATH, CONF_FACILITY_NAME: FACILITY_NAME},
        options={
            CONF_TRAILS: ["101", "102"],
            CONF_SCAN_INTERVAL: 60,
            CONF_ACTIVE_START: 6,
            CONF_ACTIVE_END: 22,
        },
    )


@pytest.fixture
def setup_entry(hass: HomeAssistant) -> Callable[[MockConfigEntry], Awaitable[None]]:
    """Return a function that adds a config entry and sets it up."""

    async def _setup(entry: MockConfigEntry) -> None:
        if hass.config_entries.async_get_entry(entry.entry_id) is None:
            entry.add_to_hass(hass)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    return _setup


@pytest.fixture
def bus_events(hass: HomeAssistant) -> list[dict[str, object]]:
    """Collect the data of every ``skidspar_update`` event."""
    collected: list[dict[str, object]] = []

    @callback
    def _collect(event: Event) -> None:
        collected.append(dict(event.data))

    hass.bus.async_listen(EVENT_BUS_UPDATE, _collect)
    return collected
