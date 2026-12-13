"""Event entities for Skidspår: grooming, status changes and new reports."""

from __future__ import annotations

from homeassistant.components.event import EventEntity, EventEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import EVENT_GROOMED, EVENT_NEW_REPORT, EVENT_STATUS_CHANGED
from .coordinator import SkidsparConfigEntry, SkidsparCoordinator
from .entity import SkidsparFacilityEntity, SkidsparTrailEntity
from .models import ChangeEvent

PARALLEL_UPDATES = 0

TRAIL_EVENT = EventEntityDescription(
    key="trail_update",
    translation_key="trail_update",
    event_types=[EVENT_GROOMED, EVENT_STATUS_CHANGED],
)
FACILITY_EVENT = EventEntityDescription(
    key="facility_update",
    translation_key="facility_update",
    event_types=[EVENT_NEW_REPORT],
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkidsparConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up event entities."""
    coordinator = entry.runtime_data
    entities: list[EventEntity] = [SkidsparFacilityEvent(coordinator)]
    entities.extend(
        SkidsparTrailEvent(coordinator, trail_id) for trail_id in coordinator.data.trails
    )
    async_add_entities(entities)


class SkidsparTrailEvent(SkidsparTrailEntity, EventEntity):
    """Fires when a trail is groomed or its status changes."""

    entity_description = TRAIL_EVENT

    def __init__(self, coordinator: SkidsparCoordinator, trail_id: int) -> None:
        """Initialize the event entity."""
        # Events from the data present at setup were already handled.
        self._handled_generation = coordinator.data.generation
        super().__init__(coordinator, trail_id, TRAIL_EVENT.key)
        self._attr_extra_state_attributes = {
            "url": coordinator.client.url(f"{coordinator.facility_path}/spar/{trail_id}")
        }

    def _update_from_data(self) -> None:
        super()._update_from_data()
        data = self.coordinator.data
        if data.generation == self._handled_generation:
            return
        self._handled_generation = data.generation
        events: tuple[ChangeEvent, ...] = tuple(
            e for e in data.events if e.trail_id == self._trail_id
        )
        for event in events:
            self._trigger_event(str(event.change), dict(event.attributes))


class SkidsparFacilityEvent(SkidsparFacilityEntity, EventEntity):
    """Fires when the facility gets a new report."""

    entity_description = FACILITY_EVENT

    def __init__(self, coordinator: SkidsparCoordinator) -> None:
        """Initialize the event entity."""
        self._handled_generation = coordinator.data.generation
        super().__init__(coordinator, FACILITY_EVENT.key)
        self._attr_extra_state_attributes = {
            "url": coordinator.client.url(coordinator.facility_path)
        }

    def _update_from_data(self) -> None:
        data = self.coordinator.data
        if data.generation == self._handled_generation:
            return
        self._handled_generation = data.generation
        events: tuple[ChangeEvent, ...] = tuple(e for e in data.events if e.trail_id is None)
        for event in events:
            self._trigger_event(str(event.change), dict(event.attributes))
