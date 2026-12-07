"""Diagnostics for Skidspår."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import SkidsparConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SkidsparConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry.

    All data comes from public pages. Reporter names are never parsed.
    """
    coordinator = entry.runtime_data
    data = coordinator.data
    return {
        "entry": {
            "data": dict(entry.data),
            "options": dict(entry.options),
        },
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "last_exception": repr(coordinator.last_exception)
            if coordinator.last_exception
            else None,
            "scan_interval_min": coordinator.scan_interval_min,
            "active_hours": [coordinator.active_start, coordinator.active_end],
            "selected_trails": coordinator.selected_trails,
            "quiet": coordinator.quiet,
            "dormant": coordinator.dormant,
        },
        "data": None
        if data is None
        else {
            "fetched": data.fetched.isoformat(),
            "facility": asdict(data.facility),
            "selected": sorted(data.trails),
            "events": [asdict(event) for event in data.events],
            "generation": data.generation,
        },
    }
