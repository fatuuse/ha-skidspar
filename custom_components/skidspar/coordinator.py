"""Data update coordinator for Skidspår."""

from __future__ import annotations

from datetime import datetime, tzinfo

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    SkidsparClient,
    SkidsparConnectionError,
    SkidsparError,
    SkidsparNotFoundError,
    SkidsparRateLimitedError,
)
from .const import (
    CONF_ACTIVE_END,
    CONF_ACTIVE_START,
    CONF_FACILITY_PATH,
    CONF_KNOWN_TRAILS,
    CONF_SCAN_INTERVAL,
    CONF_TRAILS,
    DEFAULT_ACTIVE_END,
    DEFAULT_ACTIVE_START,
    DEFAULT_SCAN_INTERVAL_MIN,
    DOMAIN,
    EVENT_BUS_UPDATE,
    LOGGER,
    MANUAL_REFRESH_MIN_AGE_S,
    SCHEDULE_STEP_MIN,
    TRAIL_ENTITY_KEYS,
)
from .models import Facility, SkidsparData
from .parser import SkidsparParseError, parse_facility, parse_facility_data
from .shared import get_throttle
from .summaries import (
    bus_event_data,
    detect_changes,
    is_dormant,
    is_quiet,
    keep_stable_times,
    missing_trails,
    new_trails,
    select_trails,
    should_refresh,
)

type SkidsparConfigEntry = ConfigEntry[SkidsparCoordinator]

ISSUE_KEYS = ("facility_not_found", "trails_removed", "invalid_page", "new_trails")


class SkidsparCoordinator(DataUpdateCoordinator[SkidsparData]):
    """Fetch one facility page; it holds every trail and the reports."""

    config_entry: SkidsparConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SkidsparConfigEntry,
        client: SkidsparClient,
        site_tz: tzinfo,
    ) -> None:
        """Initialize the coordinator.

        There is no fixed update interval: ``async_setup_schedule`` triggers
        refreshes on the clock within the active hours.
        """
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=None,
        )
        self.client = client
        self.facility_path: str = entry.data[CONF_FACILITY_PATH]
        self.selected_trails: list[int] = [int(t) for t in entry.options.get(CONF_TRAILS, [])]
        self.scan_interval_min = int(
            entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_MIN)
        )
        self.active_start = int(entry.options.get(CONF_ACTIVE_START, DEFAULT_ACTIVE_START))
        self.active_end = int(entry.options.get(CONF_ACTIVE_END, DEFAULT_ACTIVE_END))
        self._site_tz = site_tz
        self._generation = 0

    @callback
    def async_setup_schedule(self) -> CALLBACK_TYPE:
        """Check every quarter hour whether the facility page is due."""
        LOGGER.debug(
            "%s: schedule started (window %02d-%02d, every %d min, checked every %d min)",
            self.facility_path,
            self.active_start,
            self.active_end,
            self.scan_interval_min,
            SCHEDULE_STEP_MIN,
        )
        return async_track_time_change(
            self.hass,
            self._async_tick,
            minute=list(range(0, 60, SCHEDULE_STEP_MIN)),
            second=0,
        )

    @property
    def dormant(self) -> bool:
        """Return True when the facility has been quiet for a while (off season)."""
        if self.data is None:
            return False
        return is_dormant(self.data.facility, dt_util.now(self._site_tz))

    @property
    def quiet(self) -> bool:
        """Return True when nothing was groomed or reported for a couple of days."""
        if self.data is None:
            return False
        return is_quiet(self.data.facility, dt_util.now(self._site_tz))

    async def async_manual_refresh(self) -> None:
        """Fetch now, for the refresh button. Presses right after a fetch are ignored."""
        if self.data is not None:
            age = (dt_util.now(self._site_tz) - self.data.fetched).total_seconds()
            if age < MANUAL_REFRESH_MIN_AGE_S:
                LOGGER.debug(
                    "%s: manual refresh ignored, data is %.0f s old", self.facility_path, age
                )
                return
        LOGGER.debug("%s: manual refresh", self.facility_path)
        await self.async_refresh()
        if not self.last_update_success:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="refresh_failed",
                translation_placeholders={"error": str(self.last_exception)},
            )

    @callback
    def _async_tick(self, now: datetime) -> None:
        local = now.astimezone(self._site_tz)
        paused = get_throttle(self.hass).paused_for()
        if paused > 0:
            LOGGER.debug(
                "%s: tick %s skipped, the site asked for a pause (%.0f s left)",
                self.facility_path,
                local.strftime("%H:%M"),
                paused,
            )
            return
        dormant = self.dormant
        quiet = self.quiet
        if not should_refresh(
            local,
            self.active_start,
            self.active_end,
            self.scan_interval_min,
            quiet=quiet,
            dormant=dormant,
        ):
            LOGGER.debug(
                "%s: tick %s skipped (window %02d-%02d, every %d min, quiet=%s, dormant=%s)",
                self.facility_path,
                local.strftime("%H:%M"),
                self.active_start,
                self.active_end,
                self.scan_interval_min,
                quiet,
                dormant,
            )
            return
        LOGGER.debug("%s: tick %s starts a refresh", self.facility_path, local.strftime("%H:%M"))
        self.config_entry.async_create_background_task(
            self.hass, self.async_request_refresh(), f"{DOMAIN} scheduled refresh"
        )

    async def _async_update_data(self) -> SkidsparData:
        """Fetch and parse the facility page."""
        now = dt_util.now(self._site_tz)
        facility = await self._async_fetch_facility(now)

        trails = select_trails(facility, self.selected_trails)
        if self.data is not None:
            trails = keep_stable_times(self.data.trails, trails)
        self._update_missing_issue(facility)
        events = detect_changes(self.data, facility, trails)
        self._generation += 1
        for event in events:
            LOGGER.debug(
                "%s: event %s trail=%s (%s)",
                self.facility_path,
                event.change,
                event.trail_id,
                ", ".join(f"{k}={v}" for k, v in event.attributes.items() if k != "comment"),
            )
            self.hass.bus.async_fire(EVENT_BUS_UPDATE, bus_event_data(event, facility, trails))
        LOGGER.debug(
            "%s: %d trails on page, %d selected, %d reports, %d events",
            self.facility_path,
            len(facility.trails),
            len(trails),
            len(facility.reports),
            len(events),
        )
        return SkidsparData(
            facility=facility,
            fetched=now,
            trails=trails,
            events=events,
            generation=self._generation,
        )

    async def _async_fetch_facility(self, now: datetime) -> Facility:
        """Fetch the facility: the light ``.data`` response first, then the page."""
        for facility_only in (True, False):
            try:
                text = await self.client.async_get_facility_data(
                    self.facility_path, facility_only=facility_only
                )
                facility = await self.hass.async_add_executor_job(
                    parse_facility_data, text, self.facility_path, now
                )
            except SkidsparNotFoundError as err:
                raise self._not_found(err) from err
            except SkidsparConnectionError as err:
                # Another variant of the page will not help when the site is
                # down or asks us to slow down: fail without more requests.
                raise self._connection_failed(err) from err
            except (SkidsparError, SkidsparParseError) as err:
                LOGGER.debug(
                    "%s: .data (light=%s) not usable: %r",
                    self.facility_path,
                    facility_only,
                    err,
                )
            else:
                LOGGER.debug("%s: parsed .data (light=%s)", self.facility_path, facility_only)
                self._delete_issue("facility_not_found")
                self._delete_issue("invalid_page")
                return facility
        LOGGER.debug("%s: falling back to the HTML page", self.facility_path)
        return await self._async_fetch_facility_page(now)

    def _connection_failed(self, err: SkidsparConnectionError) -> UpdateFailed:
        """Return the error to raise when the site cannot be used right now."""
        if isinstance(err, SkidsparRateLimitedError):
            return UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="rate_limited",
                translation_placeholders={"minutes": str(max(round(err.retry_after / 60), 1))},
            )
        return UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"error": str(err)},
        )

    def _not_found(self, err: SkidsparNotFoundError) -> UpdateFailed:
        """Create the repair issue and return the error to raise."""
        LOGGER.debug("%s: facility not found: %r", self.facility_path, err)
        self._create_issue("facility_not_found", {"path": self.facility_path})
        return UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="facility_not_found",
            translation_placeholders={"path": self.facility_path},
        )

    async def _async_fetch_facility_page(self, now: datetime) -> Facility:
        try:
            html = await self.client.async_get_facility(self.facility_path)
        except SkidsparNotFoundError as err:
            raise self._not_found(err) from err
        except SkidsparConnectionError as err:
            raise self._connection_failed(err) from err
        self._delete_issue("facility_not_found")
        try:
            facility: Facility = await self.hass.async_add_executor_job(
                parse_facility, html, self.facility_path, now
            )
        except SkidsparParseError as err:
            self._create_issue("invalid_page", {"path": self.facility_path, "error": str(err)})
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="invalid_page",
                translation_placeholders={"error": str(err)},
            ) from err
        self._delete_issue("invalid_page")
        return facility

    def _update_missing_issue(self, facility: Facility) -> None:
        missing = missing_trails(facility, self.selected_trails)
        if missing:
            self._create_issue(
                "trails_removed",
                {"trails": ", ".join(str(t) for t in missing), "facility": facility.name},
            )
        else:
            self._delete_issue("trails_removed")
        self._update_new_trails_issue(facility)

    def _update_new_trails_issue(self, facility: Facility) -> None:
        """Announce trails that appeared on the page since the user last chose trails."""
        entry = self.config_entry
        on_page = [str(t.trail_id) for t in facility.trails]
        if CONF_KNOWN_TRAILS not in entry.options:
            # Older entries have no list yet: what is on the page now is the baseline.
            self.hass.config_entries.async_update_entry(
                entry, options={**entry.options, CONF_KNOWN_TRAILS: on_page}
            )
            return
        known = set(entry.options[CONF_KNOWN_TRAILS])
        new = new_trails(facility, known, self.selected_trails)
        if new:
            self._create_issue(
                "new_trails",
                {"trails": ", ".join(t.display_name for t in new), "facility": facility.name},
                severity=ir.IssueSeverity.WARNING,
            )
        else:
            self._delete_issue("new_trails")

    def _issue_id(self, key: str) -> str:
        return f"{key}_{self.config_entry.entry_id}"

    def _create_issue(
        self,
        key: str,
        placeholders: dict[str, str],
        severity: ir.IssueSeverity = ir.IssueSeverity.ERROR,
    ) -> None:
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._issue_id(key),
            is_fixable=False,
            severity=severity,
            translation_key=key,
            translation_placeholders=placeholders,
        )

    def _delete_issue(self, key: str) -> None:
        ir.async_delete_issue(self.hass, DOMAIN, self._issue_id(key))


def async_delete_issues(hass: HomeAssistant, entry_id: str) -> None:
    """Delete all repair issues created for an entry."""
    for key in ISSUE_KEYS:
        ir.async_delete_issue(hass, DOMAIN, f"{key}_{entry_id}")


def async_remove_stale_devices(hass: HomeAssistant, entry: SkidsparConfigEntry) -> None:
    """Remove trail devices and trail entities that are no longer used.

    Trail entities live on the facility device, so every old trail device goes,
    and so does every trail entity of a trail that is no longer followed or of
    a kind that no longer exists. Run after the platforms are set up, so the
    entities that stay have already moved to the facility device.
    """
    entities = er.async_get(hass)
    wanted = {
        f"trail_{trail_id}_{key}"
        for trail_id in entry.options.get(CONF_TRAILS, [])
        for key in TRAIL_ENTITY_KEYS
    }
    for entity in er.async_entries_for_config_entry(entities, entry.entry_id):
        if entity.unique_id.startswith("trail_") and entity.unique_id not in wanted:
            LOGGER.debug("Removing entity %s", entity.entity_id)
            entities.async_remove(entity.entity_id)
    devices = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
        idents = {ident for domain, ident in device.identifiers if domain == DOMAIN}
        if any(ident.startswith("trail_") for ident in idents):
            LOGGER.debug("Removing trail device %s", idents)
            devices.async_update_device(device.id, remove_config_entry_id=entry.entry_id)
