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
USER_AGENT: Final = "HomeAssistant-Skidspar/0.1.1"

CONF_FACILITY_PATH: Final = "facility_path"
CONF_FACILITY_NAME: Final = "facility_name"
CONF_QUERY: Final = "query"
CONF_FACILITY: Final = "facility"
CONF_TRAILS: Final = "trails"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_ACTIVE_START: Final = "active_start"
CONF_ACTIVE_END: Final = "active_end"

# One request per refresh: the facility page holds every trail and the reports.
# Every hour between 06:00 and 22:00 by default.
DEFAULT_SCAN_INTERVAL_MIN: Final = 60
MIN_SCAN_INTERVAL_MIN: Final = 15
MAX_SCAN_INTERVAL_MIN: Final = 240
SCHEDULE_STEP_MIN: Final = 15
# Quiet spell: with nothing groomed or reported for this many hours, the facility
# is fetched at most this often (the normal interval resumes when something happens).
QUIET_AFTER_HOURS: Final = 48
QUIET_INTERVAL_MIN: Final = 180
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
