"""Parse Swedish date strings from skidspar.se (no Home Assistant imports)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta, tzinfo
import re
from typing import Final

EMPTY_VALUES: Final = frozenset({"", "-", "--", "---", "–", "—", "saknas", "okänt"})

MONTHS: Final[dict[str, int]] = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "maj": 5,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "okt": 10,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}

_TIME = r"(?:\s*(?:kl\.?|klockan)?\s*(?P<hour>\d{1,2})[:.](?P<minute>\d{2}))?"
_ISO_RE: Final = re.compile(
    r"^(?P<year>\d{4})-(?P<month>\d{1,2})-(?P<day>\d{1,2})(?:[ t]|$)" + _TIME
)
_RELATIVE_DAY_RE: Final = re.compile(r"^(?P<word>idag|i dag|igår|i går|förrgår|i förrgår)" + _TIME)
_DAY_MONTH_NAME_RE: Final = re.compile(
    r"^(?P<day>\d{1,2})\s+(?P<month>[a-zåäö]{3})[a-zåäö]*\.?(?:\s+(?P<year>\d{4}))?" + _TIME
)
_DAY_MONTH_NUM_RE: Final = re.compile(
    r"^(?P<day>\d{1,2})/(?P<month>\d{1,2})(?:[/-](?P<year>\d{2,4}))?" + _TIME
)
_AGO_RE: Final = re.compile(
    r"^(?:för\s+)?(?P<amount>\d+|en|ett)\s+"
    r"(?P<unit>minut|minuter|min|timme|timmar|tim|h|dag|dagar|vecka|veckor)\s+sedan"
)
_WEEKDAY_PREFIX_RE: Final = re.compile(r"^(?:mån|tis|ons|tors|tor|fre|lör|sön)[a-zåäö]*\.?,?\s+")

_AGO_UNITS: Final[dict[str, timedelta]] = {
    "minut": timedelta(minutes=1),
    "minuter": timedelta(minutes=1),
    "min": timedelta(minutes=1),
    "timme": timedelta(hours=1),
    "timmar": timedelta(hours=1),
    "tim": timedelta(hours=1),
    "h": timedelta(hours=1),
    "dag": timedelta(days=1),
    "dagar": timedelta(days=1),
    "vecka": timedelta(weeks=1),
    "veckor": timedelta(weeks=1),
}
_RELATIVE_DAYS: Final[dict[str, int]] = {
    "idag": 0,
    "i dag": 0,
    "igår": 1,
    "i går": 1,
    "förrgår": 2,
    "i förrgår": 2,
}


def normalize_text(value: str | None) -> str | None:
    """Collapse whitespace and map placeholder values to None."""
    if value is None:
        return None
    text = " ".join(value.split())
    if text.lower() in EMPTY_VALUES:
        return None
    return text


def _combine(day: date, match: re.Match[str], tz: tzinfo) -> datetime:
    hour = match.group("hour")
    minute = match.group("minute")
    clock = time(int(hour), int(minute)) if hour is not None and minute is not None else time(0, 0)
    return datetime.combine(day, clock, tzinfo=tz)


def _resolve_year(day: int, month: int, year: str | None, now: datetime) -> date:
    if year is not None:
        full_year = int(year)
        if full_year < 100:
            full_year += 2000
        return date(full_year, month, day)
    candidate = date(now.year, month, day)
    # Dates without a year are in the past; a date ahead of today is last season.
    if candidate > now.date() + timedelta(days=1):
        candidate = date(now.year - 1, month, day)
    return candidate


def _from_iso(match: re.Match[str], now: datetime) -> datetime:
    day = date(int(match["year"]), int(match["month"]), int(match["day"]))
    return _combine(day, match, now.tzinfo or UTC)


def _from_relative_day(match: re.Match[str], now: datetime) -> datetime:
    day = now.date() - timedelta(days=_RELATIVE_DAYS[match["word"]])
    return _combine(day, match, now.tzinfo or UTC)


def _from_ago(match: re.Match[str], now: datetime) -> datetime:
    amount = 1 if match["amount"] in ("en", "ett") else int(match["amount"])
    return (now - amount * _AGO_UNITS[match["unit"]]).replace(second=0, microsecond=0)


def _from_month_name(match: re.Match[str], now: datetime) -> datetime | None:
    month = MONTHS.get(match["month"])
    if month is None:
        return None
    day = _resolve_year(int(match["day"]), month, match["year"], now)
    return _combine(day, match, now.tzinfo or UTC)


def _from_month_number(match: re.Match[str], now: datetime) -> datetime:
    day = _resolve_year(int(match["day"]), int(match["month"]), match["year"], now)
    return _combine(day, match, now.tzinfo or UTC)


_PARSERS: Final[
    tuple[tuple[re.Pattern[str], Callable[[re.Match[str], datetime], datetime | None]], ...]
] = (
    (_ISO_RE, _from_iso),
    (_RELATIVE_DAY_RE, _from_relative_day),
    (_AGO_RE, _from_ago),
    (_DAY_MONTH_NAME_RE, _from_month_name),
    (_DAY_MONTH_NUM_RE, _from_month_number),
)


def parse_swedish_datetime(value: str | None, now: datetime) -> datetime | None:
    """Parse a date string as shown on skidspar.se.

    ``now`` must be timezone aware; its timezone is used for the result.
    Returns None when the text is empty or not recognised.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone aware")
    text = normalize_text(value)
    if text is None:
        return None
    lowered = text.lower().removeprefix("senast spårat").strip(" :")
    lowered = _WEEKDAY_PREFIX_RE.sub("", lowered)
    for pattern, handler in _PARSERS:
        if match := pattern.match(lowered):
            try:
                return handler(match, now)
            except ValueError:
                return None
    return None
