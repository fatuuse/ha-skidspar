"""Tests for the diagnostics download."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
import json
from unittest.mock import MagicMock

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.skidspar.diagnostics import async_get_config_entry_diagnostics
from homeassistant.core import HomeAssistant

Setup = Callable[[MockConfigEntry], Awaitable[None]]


async def test_diagnostics(
    hass: HomeAssistant, mock_client: MagicMock, mock_entry: MockConfigEntry, setup_entry: Setup
) -> None:
    """The diagnostics describe the entry and the schedule and can be serialized."""
    await setup_entry(mock_entry)

    data = await async_get_config_entry_diagnostics(hass, mock_entry)

    assert data["entry"]["data"]["facility_path"] == "/stockholm/varmdo/ingaro-golfbana"
    assert data["coordinator"]["last_update_success"] is True
    assert data["coordinator"]["selected_trails"] == [101, 102]
    assert data["coordinator"]["active_hours"] == [6, 22]
    assert "quiet" in data["coordinator"]
    assert "dormant" in data["coordinator"]
    assert json.dumps(data, default=str)
    assert "author" not in json.dumps(data, default=str).lower()
