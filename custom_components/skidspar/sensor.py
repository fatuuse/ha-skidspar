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
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import STATE_MAX_LENGTH
from .coordinator import SkidsparConfigEntry, SkidsparCoordinator
from .entity import SkidsparFacilityEntity, SkidsparTrailEntity
from .models import SkidsparData, Trail
from .summaries import rating_label, report_attributes, truncate_state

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


def _trail_info(trail: Trail) -> Attributes:
    """Return the fixed facts about a trail."""
    return {
        "trail_id": trail.trail_id,
        "length_km": trail.length_km,
        "active": trail.active,
        "classic_track": trail.classic,
        "skate_track": trail.skate,
        "lit": trail.lit,
        "artificial_snow": trail.artificial_snow,
        "dogs_allowed": trail.dogs_allowed,
        "track_fee": trail.track_fee,
    }


def _rating(trail: Trail) -> float | None:
    """Return the classic rating, or the skate rating for a skate-only trail."""
    if trail.classic_quality is not None:
        return trail.classic_quality
    return trail.skate_quality


TRAIL_SENSORS: tuple[SkidsparTrailSensorDescription, ...] = (
    SkidsparTrailSensorDescription(
        key="last_groomed",
        translation_key="trail_last_groomed",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda trail: trail.last_groomed,
        attrs_fn=lambda trail: {
            "classic": _iso(trail.last_groomed_classic),
            "skate": _iso(trail.last_groomed_skate),
            **_trail_info(trail),
        },
    ),
    SkidsparTrailSensorDescription(
        key="rating",
        translation_key="trail_rating",
        suggested_display_precision=1,
        value_fn=_rating,
        attrs_fn=lambda trail: {
            "classic_rating": trail.classic_quality,
            "classic_rating_text": rating_label(trail.classic_quality),
            "skate_rating": trail.skate_quality,
            "skate_rating_text": rating_label(trail.skate_quality),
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
        attrs = description.attrs_fn(trail) if description.attrs_fn else {}
        self._attr_extra_state_attributes = {**attrs, "url": self._url}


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
