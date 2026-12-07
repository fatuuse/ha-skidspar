"""Sensors for Skidspår."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import EntityCategory, UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import STATE_MAX_LENGTH
from .coordinator import SkidsparConfigEntry, SkidsparCoordinator
from .entity import SkidsparFacilityEntity, SkidsparTrailEntity
from .models import SkidsparData, Trail
from .summaries import report_attributes, truncate_state

PARALLEL_UPDATES = 0

SensorValue = str | int | float | datetime | None
Attributes = dict[str, str | int | float | bool | None]


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


@dataclass(frozen=True, kw_only=True)
class SkidsparTrailSensorDescription(SensorEntityDescription):
    """Describes a trail sensor."""

    value_fn: Callable[[Trail], SensorValue]
    attrs_fn: Callable[[Trail], Attributes] | None = None


@dataclass(frozen=True, kw_only=True)
class SkidsparFacilitySensorDescription(SensorEntityDescription):
    """Describes a facility sensor."""

    value_fn: Callable[[SkidsparData], SensorValue]
    attrs_fn: Callable[[SkidsparData], Attributes] | None = None


TRAIL_SENSORS: tuple[SkidsparTrailSensorDescription, ...] = (
    SkidsparTrailSensorDescription(
        key="last_groomed",
        translation_key="last_groomed",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda trail: trail.last_groomed,
        attrs_fn=lambda trail: {
            "classic": _iso(trail.last_groomed_classic),
            "skate": _iso(trail.last_groomed_skate),
        },
    ),
    SkidsparTrailSensorDescription(
        key="classic_quality",
        translation_key="classic_quality",
        suggested_display_precision=1,
        value_fn=lambda trail: trail.classic_quality,
    ),
    SkidsparTrailSensorDescription(
        key="skate_quality",
        translation_key="skate_quality",
        suggested_display_precision=1,
        value_fn=lambda trail: trail.skate_quality,
    ),
    SkidsparTrailSensorDescription(
        key="length",
        translation_key="length",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda trail: trail.length_km,
        attrs_fn=lambda trail: {
            "active": trail.active,
            "classic": trail.classic,
            "skate": trail.skate,
            "lit": trail.lit,
            "artificial_snow": trail.artificial_snow,
            "dogs_allowed": trail.dogs_allowed,
            "track_fee": trail.track_fee,
        },
    ),
)


def _latest_comment(data: SkidsparData) -> str | None:
    report = data.facility.latest_report
    return truncate_state(report.comment if report else None, STATE_MAX_LENGTH)


def _latest_attrs(data: SkidsparData) -> Attributes:
    report = data.facility.latest_report
    return dict(report_attributes(report)) if report else {}


FACILITY_SENSORS: tuple[SkidsparFacilitySensorDescription, ...] = (
    SkidsparFacilitySensorDescription(
        key="latest_report",
        translation_key="latest_report",
        value_fn=_latest_comment,
        attrs_fn=_latest_attrs,
    ),
    SkidsparFacilitySensorDescription(
        key="latest_report_date",
        translation_key="latest_report_date",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda data: (
            data.facility.latest_report.created if data.facility.latest_report else None
        ),
    ),
    SkidsparFacilitySensorDescription(
        key="news",
        translation_key="news",
        value_fn=lambda data: truncate_state(data.facility.news, STATE_MAX_LENGTH),
        attrs_fn=lambda data: {"full_text": data.facility.news},
    ),
    SkidsparFacilitySensorDescription(
        key="last_fetched",
        translation_key="last_fetched",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.fetched,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkidsparConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors."""
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        SkidsparFacilitySensor(coordinator, description) for description in FACILITY_SENSORS
    ]
    entities.extend(
        SkidsparTrailSensor(coordinator, trail_id, description)
        for trail_id in coordinator.data.trails
        for description in TRAIL_SENSORS
    )
    async_add_entities(entities)


class SkidsparTrailSensor(SkidsparTrailEntity, SensorEntity):
    """Sensor for one trail value."""

    entity_description: SkidsparTrailSensorDescription

    def __init__(
        self,
        coordinator: SkidsparCoordinator,
        trail_id: int,
        description: SkidsparTrailSensorDescription,
    ) -> None:
        """Initialize the sensor."""
        self.entity_description = description
        super().__init__(coordinator, trail_id, description.key)

    def _update_from_data(self) -> None:
        super()._update_from_data()
        trail = self._trail()
        if trail is None:
            return
        description = self.entity_description
        self._attr_native_value = description.value_fn(trail)
        self._attr_extra_state_attributes = (
            description.attrs_fn(trail) if description.attrs_fn else None
        )


class SkidsparFacilitySensor(SkidsparFacilityEntity, SensorEntity):
    """Sensor for one facility value."""

    entity_description: SkidsparFacilitySensorDescription

    def __init__(
        self,
        coordinator: SkidsparCoordinator,
        description: SkidsparFacilitySensorDescription,
    ) -> None:
        """Initialize the sensor."""
        self.entity_description = description
        super().__init__(coordinator, description.key)

    def _update_from_data(self) -> None:
        data = self.coordinator.data
        description = self.entity_description
        self._attr_native_value = description.value_fn(data)
        self._attr_extra_state_attributes = (
            description.attrs_fn(data) if description.attrs_fn else None
        )
