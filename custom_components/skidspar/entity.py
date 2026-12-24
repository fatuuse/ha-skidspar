"""Base entities for Skidspår."""

from __future__ import annotations

import inspect
from typing import Final

from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SkidsparCoordinator
from .models import Trail

MANUFACTURER = "Skidspår.se"

# Newer Home Assistant versions want ``via_device_id``; older ones only know ``via_device``.
# Both the registry and DeviceInfo must know the new name before it is used.
_HAS_VIA_DEVICE_ID: Final = "via_device_id" in inspect.signature(
    dr.DeviceRegistry.async_get_or_create
).parameters and "via_device_id" in getattr(DeviceInfo, "__annotations__", {})


def facility_identifier(path: str) -> str:
    """Return a device/unique id fragment for a facility path."""
    return path.strip("/").replace("/", "_")


FACILITY_MODEL: Final = "Anläggning"
TRAIL_MODEL: Final = "Skidspår"


def _facility_device_info(coordinator: SkidsparCoordinator) -> DeviceInfo:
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


def _facility_device_id(coordinator: SkidsparCoordinator) -> str:
    """Return the registry id of the facility device, creating it if needed.

    Built from the same values as ``_facility_device_info`` without reading
    the DeviceInfo back (DeviceInfo is a dataclass in newer Home Assistant).
    """
    facility = coordinator.data.facility
    device = dr.async_get(coordinator.hass).async_get_or_create(
        config_entry_id=coordinator.config_entry.entry_id,
        identifiers={(DOMAIN, facility_identifier(facility.path))},
        name=facility.name,
        manufacturer=MANUFACTURER,
        model=FACILITY_MODEL,
        entry_type=DeviceEntryType.SERVICE,
        configuration_url=coordinator.client.url(facility.path),
    )
    return device.id


def _trail_device_info(coordinator: SkidsparCoordinator, trail: Trail) -> DeviceInfo:
    """Return the DeviceInfo of a trail device, linked to its facility."""
    facility = coordinator.data.facility
    identifiers = {(DOMAIN, f"trail_{trail.trail_id}")}
    name = f"{facility.name} {trail.display_name}"
    url = coordinator.client.url(f"{facility.path}/spar/{trail.trail_id}")
    if _HAS_VIA_DEVICE_ID:
        return DeviceInfo(  # type: ignore[call-arg]
            identifiers=identifiers,
            name=name,
            manufacturer=MANUFACTURER,
            model=TRAIL_MODEL,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=url,
            via_device_id=_facility_device_id(coordinator),
        )
    return DeviceInfo(
        identifiers=identifiers,
        name=name,
        manufacturer=MANUFACTURER,
        model=TRAIL_MODEL,
        entry_type=DeviceEntryType.SERVICE,
        configuration_url=url,
        via_device=(DOMAIN, facility_identifier(facility.path)),
    )


class SkidsparFacilityEntity(CoordinatorEntity[SkidsparCoordinator]):
    """Entity attached to the facility device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SkidsparCoordinator, key: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        facility = coordinator.data.facility
        ident = facility_identifier(facility.path)
        self._attr_unique_id = f"{ident}_{key}"
        self._attr_device_info = _facility_device_info(coordinator)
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
        trail = coordinator.data.trails[trail_id]
        self._present = True
        self._attr_unique_id = f"trail_{trail_id}_{key}"
        self._attr_device_info = _trail_device_info(coordinator, trail)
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
