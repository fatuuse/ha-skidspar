"""Button entity for Skidspår: fetch the latest status now."""

from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity, ButtonEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SkidsparConfigEntry, SkidsparCoordinator
from .entity import SkidsparFacilityEntity

PARALLEL_UPDATES = 1

REFRESH_BUTTON = ButtonEntityDescription(
    key="refresh",
    translation_key="refresh",
    device_class=ButtonDeviceClass.UPDATE,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkidsparConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the refresh button."""
    async_add_entities([SkidsparRefreshButton(entry.runtime_data)])


class SkidsparRefreshButton(SkidsparFacilityEntity, ButtonEntity):
    """Fetches the facility page outside the normal schedule."""

    entity_description = REFRESH_BUTTON

    def __init__(self, coordinator: SkidsparCoordinator) -> None:
        """Initialize the button."""
        super().__init__(coordinator, REFRESH_BUTTON.key)

    async def async_press(self) -> None:
        """Fetch the latest status now."""
        await self.coordinator.async_manual_refresh()
