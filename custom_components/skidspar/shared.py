"""State shared by every Skidspår config entry and the config flow."""

from __future__ import annotations

from typing import Final

from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .ratelimit import Throttle

# hass.data is used here on purpose: the pacing and any rate-limit pause must be
# shared by all facilities and the config flow, which a single entry cannot hold.
THROTTLE_KEY: Final[HassKey[Throttle]] = HassKey(f"{DOMAIN}_throttle")


@callback
def get_throttle(hass: HomeAssistant) -> Throttle:
    """Return the throttle shared by every request to skidspar.se."""
    return hass.data.setdefault(THROTTLE_KEY, Throttle())
