"""Base entities for Skidspår.

All entities, the followed trails included, belong to one device: the facility.
"""

from __future__ import annotations

from typing import Final

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SkidsparCoordinator
from .models import Trail

MANUFACTURER: Final = "Skidspår.se"
FACILITY_MODEL: Final = "Anläggning"


def facility_identifier(path: str) -> str:
    """Return a device/unique id fragment for a facility path."""
    return path.strip("/").replace("/", "_")


def facility_device_info(coordinator: SkidsparCoordinator) -> DeviceInfo:
    """Return the DeviceInfo of the facility device."""
    facility = coordinator.data.facility
    return DeviceInfo(
        identifiers={(DOMAIN, facility_identifier(facility.path))},
        name=facility.name,
        manufacturer=MANUFACTURER,
        model=FACILITY_MODEL,
        entry_type=DeviceEntryType.SERVICE,
        configuration_url=coordinator.client.url(facility.path),
    )


class SkidsparFacilityEntity(CoordinatorEntity[SkidsparCoordinator]):
    """Entity about the facility as a whole."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SkidsparCoordinator, key: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        ident = facility_identifier(coordinator.data.facility.path)
        self._attr_unique_id = f"{ident}_{key}"
        self._attr_device_info = facility_device_info(coordinator)
        self._update_from_data()

    def _update_from_data(self) -> None:
        """Copy values from coordinator data into _attr_ fields."""

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_from_data()
        super()._handle_coordinator_update()


class SkidsparTrailEntity(CoordinatorEntity[SkidsparCoordinator]):
    """Entity about one followed trail, on the facility device.

    The trail name is put into the entity name through the ``trail``
    translation placeholder.
    """

    _attr_has_entity_name = True

    def __init__(self, coordinator: SkidsparCoordinator, trail_id: int, key: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._trail_id = trail_id
        trail = coordinator.data.trails[trail_id]
        self._present = True
        self._url = coordinator.client.url(f"{coordinator.facility_path}/spar/{trail_id}")
        self._attr_unique_id = f"trail_{trail_id}_{key}"
        self._attr_translation_placeholders = {"trail": trail.display_name}
        self._attr_device_info = facility_device_info(coordinator)
        self._update_from_data()

    @property
    def available(self) -> bool:
        """Return True when the coordinator works and the trail is listed."""
        return super().available and self._present

    def _trail(self) -> Trail | None:
        return self.coordinator.data.trails.get(self._trail_id)

    def _update_from_data(self) -> None:
        """Copy values from coordinator data into _attr_ fields."""
        self._present = self._trail() is not None

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_from_data()
        super()._handle_coordinator_update()
