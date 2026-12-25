"""Constants for the Skidspår integration."""

from __future__ import annotations

import logging
from typing import Final

DOMAIN: Final = "skidspar"
LOGGER: Final = logging.getLogger(__package__)

BASE_URL: Final = "https://www.skidspar.se"
EXAMPLE_URL: Final = f"{BASE_URL}/stockholm/nacka/hellasgarden"
SITE_TIMEZONE: Final = "Europe/Stockholm"
REQUEST_TIMEOUT: Final = 20
# Politeness towards the site: at least this many seconds between two requests,
# shared by every facility and the config flow.
MIN_REQUEST_INTERVAL_S: Final = 3.0
# Retries after a timeout or a server error (5xx), with these waits in seconds.
RETRY_DELAYS_S: Final = (5.0, 15.0)
# After HTTP 429 (or 503 with Retry-After): pause this long when the site gives
# no Retry-After, and never longer than the cap.
RATE_LIMIT_DEFAULT_S: Final = 15 * 60
RATE_LIMIT_MAX_S: Final = 6 * 60 * 60
USER_AGENT: Final = "HomeAssistant-Skidspar/0.4.0"

CONF_FACILITY_PATH: Final = "facility_path"
CONF_FACILITY_NAME: Final = "facility_name"
CONF_QUERY: Final = "query"
CONF_FACILITY: Final = "facility"
CONF_TRAILS: Final = "trails"
# Every trail id on the page when the user last chose trails; newer ones are announced.
CONF_KNOWN_TRAILS: Final = "known_trails"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_ACTIVE_START: Final = "active_start"
CONF_ACTIVE_END: Final = "active_end"

# One request per refresh: the facility page holds every trail and the reports.
# Every sixth hour between 06:00 and 22:00 by default (06:00, 12:00, 18:00).
DEFAULT_SCAN_INTERVAL_MIN: Final = 360
MIN_SCAN_INTERVAL_H: Final = 1
MAX_SCAN_INTERVAL_H: Final = 18
SCHEDULE_STEP_MIN: Final = 15
# Quiet spell: with nothing groomed or reported for this many hours, the facility
# is fetched at most this often (the normal interval resumes when something happens).
QUIET_AFTER_HOURS: Final = 48
QUIET_INTERVAL_MIN: Final = 12 * 60
# Off season: when nothing has been groomed or reported for this many days,
# the facility is only fetched once a day.
DORMANT_AFTER_DAYS: Final = 14
DORMANT_INTERVAL_MIN: Final = 24 * 60
# The refresh button ignores presses made right after a fetch.
MANUAL_REFRESH_MIN_AGE_S: Final = 30
DEFAULT_ACTIVE_START: Final = 6
DEFAULT_ACTIVE_END: Final = 22

# Fired on the Home Assistant event bus for every detected change.
EVENT_BUS_UPDATE: Final = f"{DOMAIN}_update"

EVENT_GROOMED: Final = "groomed"
EVENT_STATUS_CHANGED: Final = "status_changed"
EVENT_NEW_REPORT: Final = "new_report"

STATE_MAX_LENGTH: Final = 255

# A broad search ("ing") can match hundreds of facilities; the list stays usable.
MAX_SEARCH_RESULTS: Final = 50

# Labels the site shows in its report dialog (checked against its own scripts).
# Status is "last groomed" as stated by the person reporting.
TRACK_STATUS_LABELS: Final[dict[int, str]] = {
    1: "Nyspårat",
    2: "Igår",
    3: "+2 dagar",
    4: "+4 dagar",
    5: "+7 dagar",
}
TRACK_RATING_LABELS: Final[dict[float, str]] = {
    0.5: "Inte bra",
    1.0: "Dåligt",
    1.5: "Ganska dåligt",
    2.0: "Sådär",
    2.5: "Helt okej",
    3.0: "Ganska bra",
    3.5: "Bra",
    4.0: "Riktigt bra",
    4.5: "Perfekt",
    5.0: "Kan inte bli bättre",
}

# Entity keys of a followed trail; every trail entity sits on the facility device.
TRAIL_ENTITY_KEYS: Final = ("last_groomed", "rating", "trail_update")
