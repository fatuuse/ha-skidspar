"""Base entities for Skidspår."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SkidsparCoordinator
from .models import Trail

MANUFACTURER = "Skidspår.se"


def facility_identifier(path: str) -> str:
    """Return a device/unique id fragment for a facility path."""
    return path.strip("/").replace("/", "_")


class SkidsparFacilityEntity(CoordinatorEntity[SkidsparCoordinator]):
    """Entity attached to the facility device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SkidsparCoordinator, key: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        facility = coordinator.data.facility
        ident = facility_identifier(facility.path)
        self._attr_unique_id = f"{ident}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, ident)},
            name=facility.name,
            manufacturer=MANUFACTURER,
            model="Anläggning",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=coordinator.client.url(facility.path),
        )
        self._update_from_data()

    def _update_from_data(self) -> None:
        """Copy values from coordinator data into _attr_ fields."""

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_from_data()
        super()._handle_coordinator_update()


class SkidsparTrailEntity(CoordinatorEntity[SkidsparCoordinator]):
    """Entity attached to a trail device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SkidsparCoordinator, trail_id: int, key: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._trail_id = trail_id
        facility = coordinator.data.facility
        trail = coordinator.data.trails[trail_id]
        self._present = True
        self._attr_unique_id = f"trail_{trail_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"trail_{trail_id}")},
            name=f"{facility.name} {trail.display_name}",
            manufacturer=MANUFACTURER,
            model="Skidspår",
            entry_type=DeviceEntryType.SERVICE,
            via_device=(DOMAIN, facility_identifier(facility.path)),
            configuration_url=coordinator.client.url(f"{facility.path}/spar/{trail_id}"),
        )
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
