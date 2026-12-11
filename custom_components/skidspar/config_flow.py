"""Config and options flow for Skidspår."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)
from homeassistant.util import dt as dt_util

from .api import (
    SkidsparClient,
    SkidsparConnectionError,
    SkidsparError,
    SkidsparNotFoundError,
)
from .const import (
    CONF_ACTIVE_END,
    CONF_ACTIVE_START,
    CONF_FACILITY,
    CONF_FACILITY_NAME,
    CONF_FACILITY_PATH,
    CONF_QUERY,
    CONF_SCAN_INTERVAL,
    CONF_TRAILS,
    DEFAULT_ACTIVE_END,
    DEFAULT_ACTIVE_START,
    DEFAULT_SCAN_INTERVAL_MIN,
    DOMAIN,
    EXAMPLE_URL,
    LOGGER,
    MAX_SCAN_INTERVAL_MIN,
    MAX_SEARCH_RESULTS,
    MIN_SCAN_INTERVAL_MIN,
    SCHEDULE_STEP_MIN,
    SITE_TIMEZONE,
)
from .models import Facility, SearchResult, Trail
from .parser import (
    InvalidFacilityUrlError,
    SkidsparParseError,
    debug_page_data,
    looks_like_url,
    normalize_facility_path,
    parse_facility,
    parse_facility_data,
    parse_search,
    parse_search_data,
)


class FlowError(Exception):
    """A user-facing flow error, carrying a translation key."""

    def __init__(self, key: str) -> None:
        """Store the error key."""
        super().__init__(key)
        self.key = key


async def _async_now(hass: HomeAssistant) -> datetime:
    tz = await dt_util.async_get_time_zone(SITE_TIMEZONE)
    return dt_util.now(tz)


async def async_load_facility(hass: HomeAssistant, path: str) -> Facility:
    """Fetch and parse a facility page, mapping errors to flow error keys."""
    client = SkidsparClient(async_get_clientsession(hass))
    try:
        now = await _async_now(hass)
        for facility_only in (True, False):
            try:
                text = await client.async_get_facility_data(path, facility_only=facility_only)
                return await hass.async_add_executor_job(parse_facility_data, text, path, now)
            except SkidsparNotFoundError:
                raise
            except (SkidsparError, SkidsparParseError) as err:
                LOGGER.debug("%s: .data (light=%s) not usable: %r", path, facility_only, err)
        html = await client.async_get_facility(path)
        return await hass.async_add_executor_job(parse_facility, html, path, now)
    except SkidsparNotFoundError as err:
        raise FlowError("not_found") from err
    except SkidsparConnectionError as err:
        raise FlowError("cannot_connect") from err
    except SkidsparParseError as err:
        raise FlowError("invalid_page") from err


def _trail_label(trail: Trail) -> str:
    label = trail.name
    if trail.length_km is not None and not label.endswith("km"):
        label = f"{label} ({trail.length_km:g} km)".replace(".", ",")
    return label if trail.active else f"{label} (inaktivt)"


def _trail_selector(facility: Facility) -> SelectSelector:
    options = [
        SelectOptionDict(
            value=str(trail.trail_id),
            label=_trail_label(trail),
        )
        for trail in facility.trails
    ]
    return SelectSelector(
        SelectSelectorConfig(options=options, multiple=True, mode=SelectSelectorMode.LIST)
    )


def _hour_selector() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=0, max=24, step=1, unit_of_measurement="h", mode=NumberSelectorMode.BOX
        )
    )


def _interval_selector() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=MIN_SCAN_INTERVAL_MIN,
            max=MAX_SCAN_INTERVAL_MIN,
            step=SCHEDULE_STEP_MIN,
            unit_of_measurement="min",
            mode=NumberSelectorMode.BOX,
        )
    )


class SkidsparConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Skidspår."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._results: list[SearchResult] = []
        self._facility: Facility | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> SkidsparOptionsFlow:
        """Return the options flow."""
        return SkidsparOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for a search term or a facility URL."""
        errors: dict[str, str] = {}
        if user_input is not None:
            query = user_input[CONF_QUERY].strip()
            try:
                if looks_like_url(query):
                    return await self._async_select_facility(normalize_facility_path(query))
                self._results = await self._async_search(query)
                return await self.async_step_facility()
            except InvalidFacilityUrlError:
                errors[CONF_QUERY] = "invalid_url"
            except FlowError as err:
                errors["base"] = err.key
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_QUERY): TextSelector()}), user_input
            ),
            errors=errors,
            description_placeholders={"example_url": EXAMPLE_URL},
        )

    async def _async_search(self, query: str) -> list[SearchResult]:
        if len(query) < 2:
            raise FlowError("query_too_short")
        client = SkidsparClient(async_get_clientsession(self.hass))
        results: list[SearchResult] = []
        try:
            data = await client.async_search_data(query)
            results = await self.hass.async_add_executor_job(parse_search_data, data)
        except (SkidsparError, SkidsparParseError) as err:
            LOGGER.debug("Search .data not usable (%r), using the page", err)
        if not results:
            try:
                html = await client.async_search(query)
            except (SkidsparConnectionError, SkidsparNotFoundError) as err:
                raise FlowError("cannot_connect") from err
            results = await self.hass.async_add_executor_job(parse_search, html)
        LOGGER.debug("Search %r gave %d results", query, len(results))
        if not results:
            raise FlowError("no_results")
        return results[:MAX_SEARCH_RESULTS]

    async def async_step_facility(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user pick one of the search results."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                return await self._async_select_facility(user_input[CONF_FACILITY])
            except FlowError as err:
                errors["base"] = err.key
        options = [
            SelectOptionDict(
                value=result.path,
                label=f"{result.name} ({result.municipality.replace('-', ' ').title()})",
            )
            for result in self._results
        ]
        return self.async_show_form(
            step_id="facility",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_FACILITY): SelectSelector(
                        SelectSelectorConfig(options=options, mode=SelectSelectorMode.LIST)
                    )
                }
            ),
            errors=errors,
            description_placeholders={"count": str(len(self._results))},
        )

    async def _async_select_facility(self, path: str) -> ConfigFlowResult:
        await self.async_set_unique_id(path)
        self._abort_if_unique_id_configured()
        self._facility = await async_load_facility(self.hass, path)
        if not self._facility.trails:
            return self.async_abort(reason="no_trails")
        return await self.async_step_trails()

    async def async_step_trails(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Let the user pick trails to follow."""
        facility = self._facility
        if facility is None:
            return await self.async_step_user()
        errors: dict[str, str] = {}
        if user_input is not None:
            trails = user_input.get(CONF_TRAILS, [])
            if not trails:
                errors[CONF_TRAILS] = "no_trails_selected"
            else:
                return self.async_create_entry(
                    title=facility.name,
                    data={CONF_FACILITY_PATH: facility.path, CONF_FACILITY_NAME: facility.name},
                    options={
                        CONF_TRAILS: trails,
                        CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL_MIN,
                        CONF_ACTIVE_START: DEFAULT_ACTIVE_START,
                        CONF_ACTIVE_END: DEFAULT_ACTIVE_END,
                    },
                )
        return self.async_show_form(
            step_id="trails",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_TRAILS, default=[str(t.trail_id) for t in facility.trails]
                    ): _trail_selector(facility)
                }
            ),
            errors=errors,
            description_placeholders={"facility": facility.name},
        )


class SkidsparOptionsFlow(OptionsFlowWithReload):
    """Options: trails, interval and a debug dump."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the options menu."""
        return self.async_show_menu(step_id="init", menu_options=["settings", "debug"])

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit trails and refresh interval."""
        path: str = self.config_entry.data[CONF_FACILITY_PATH]
        try:
            facility = await async_load_facility(self.hass, path)
        except FlowError as err:
            return self.async_abort(reason=err.key)
        errors: dict[str, str] = {}
        if user_input is not None:
            start = int(user_input[CONF_ACTIVE_START])
            end = int(user_input[CONF_ACTIVE_END])
            if not user_input.get(CONF_TRAILS):
                errors[CONF_TRAILS] = "no_trails_selected"
            elif start >= end:
                errors[CONF_ACTIVE_END] = "invalid_hours"
            else:
                return self.async_create_entry(
                    data={
                        CONF_TRAILS: user_input[CONF_TRAILS],
                        CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                        CONF_ACTIVE_START: start,
                        CONF_ACTIVE_END: end,
                    }
                )
        known = {str(t.trail_id) for t in facility.trails}
        current = [t for t in self.config_entry.options.get(CONF_TRAILS, []) if t in known]
        schema = vol.Schema(
            {
                vol.Required(CONF_TRAILS): _trail_selector(facility),
                vol.Required(CONF_SCAN_INTERVAL): _interval_selector(),
                vol.Required(CONF_ACTIVE_START): _hour_selector(),
                vol.Required(CONF_ACTIVE_END): _hour_selector(),
            }
        )
        suggested = user_input or {
            CONF_TRAILS: current,
            CONF_SCAN_INTERVAL: self.config_entry.options.get(
                CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_MIN
            ),
            CONF_ACTIVE_START: self.config_entry.options.get(
                CONF_ACTIVE_START, DEFAULT_ACTIVE_START
            ),
            CONF_ACTIVE_END: self.config_entry.options.get(CONF_ACTIVE_END, DEFAULT_ACTIVE_END),
        }
        return self.async_show_form(
            step_id="settings",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )

    async def async_step_debug(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Save the raw pages to the config folder for troubleshooting."""
        path: str = self.config_entry.data[CONF_FACILITY_PATH]
        client = SkidsparClient(async_get_clientsession(self.hass))
        pages: dict[str, str] = {}
        try:
            pages["facility.html"] = await client.async_get_facility(path)
        except (SkidsparConnectionError, SkidsparNotFoundError):
            return self.async_abort(reason="cannot_connect")
        try:
            pages["facility_light.data"] = await client.async_get_facility_data(path)
            pages["facility.data"] = await client.async_get_facility_data(path, facility_only=False)
        except (SkidsparConnectionError, SkidsparNotFoundError):
            LOGGER.debug("%s: .data could not be fetched for the debug dump", path)
        pages["facility_data.json"] = await self.hass.async_add_executor_job(
            debug_page_data, pages.get("facility_light.data", pages["facility.html"])
        )

        folder = Path(self.hass.config.path("skidspar_debug"))
        slug = path.strip("/").replace("/", "_")
        written = await self.hass.async_add_executor_job(_write_debug_files, folder, slug, pages)
        LOGGER.debug("Wrote %d debug files to %s", len(written), folder)
        return self.async_abort(
            reason="debug_saved",
            description_placeholders={"folder": str(folder), "files": ", ".join(written)},
        )


def _write_debug_files(folder: Path, slug: str, pages: dict[str, str]) -> list[str]:
    """Write pages to disk (runs in the executor)."""
    folder.mkdir(parents=True, exist_ok=True)
    names: list[str] = []
    for kind, text in pages.items():
        name = f"{slug}_{kind}"
        (folder / name).write_text(text, encoding="utf-8")
        names.append(name)
    return names
