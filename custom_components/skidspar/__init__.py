"""The Skidspår integration."""

from __future__ import annotations

from typing import Final

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .api import SkidsparClient
from .const import SITE_TIMEZONE
from .coordinator import (
    SkidsparConfigEntry,
    SkidsparCoordinator,
    async_delete_issues,
    async_remove_stale_devices,
)
from .shared import get_throttle

PLATFORMS: Final = [Platform.BUTTON, Platform.EVENT, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: SkidsparConfigEntry) -> bool:
    """Set up Skidspår from a config entry."""
    client = SkidsparClient(async_get_clientsession(hass), throttle=get_throttle(hass))
    site_tz = await dt_util.async_get_time_zone(SITE_TIMEZONE)
    coordinator = SkidsparCoordinator(
        hass, entry, client, site_tz or dt_util.get_default_time_zone()
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    entry.async_on_unload(coordinator.async_setup_schedule())
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    async_remove_stale_devices(hass, entry)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SkidsparConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: SkidsparConfigEntry) -> None:
    """Clean up repair issues when the entry is removed."""
    async_delete_issues(hass, entry.entry_id)
