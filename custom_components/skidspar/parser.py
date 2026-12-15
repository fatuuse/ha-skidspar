"""Parsers for skidspar.se pages (no Home Assistant imports).

The site has no public API. Facility pages embed their data as a React Router
turbo-stream, which is decoded into models here. Search results are read from
links in the HTML.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import html as html_lib
import re
from typing import Final
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Tag

from .dates import normalize_text, parse_swedish_datetime
from .models import Facility, Report, SearchResult, TrackReport, Trail
from .turbo_stream import (
    JsonValue,
    TurboStreamError,
    decode_page,
    decode_text,
    find_route,
)


class SkidsparParseError(Exception):
    """Raised when a page does not have the expected content."""


class InvalidFacilityUrlError(ValueError):
    """Raised when a text is not a skidspar.se facility URL or path."""


_SLUG: Final = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_FACILITY_PATH_RE: Final = re.compile(rf"^/({_SLUG})/({_SLUG})/({_SLUG})(?:/.*)?$")
_RESERVED_FIRST_SEGMENTS: Final = frozenset(
    {"om-skidspar", "nyheter", "sok", "konto", "logga-in", "api", "static"}
)
_ALLOWED_HOSTS: Final = frozenset({"skidspar.se", "www.skidspar.se"})


def _soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def _path_of(href: str) -> str | None:
    parts = urlsplit(href.strip())
    if parts.netloc and parts.netloc.lower() not in _ALLOWED_HOSTS:
        return None
    return parts.path or None


def normalize_facility_path(value: str) -> str:
    """Return ``/county/municipality/facility`` from a URL or path.

    Accepts deeper links such as a trail or report page and trims them.
    """
    text = value.strip()
    if not text:
        raise InvalidFacilityUrlError(value)
    if "://" not in text and not text.startswith("/"):
        text = f"https://{text}" if text.lower().startswith(("www.", "skidspar.se")) else f"/{text}"
    path = _path_of(text)
    if path is None:
        raise InvalidFacilityUrlError(value)
    match = _FACILITY_PATH_RE.match(path.lower().rstrip("/") or "/")
    if match is None or match.group(1) in _RESERVED_FIRST_SEGMENTS:
        raise InvalidFacilityUrlError(value)
    return f"/{match.group(1)}/{match.group(2)}/{match.group(3)}"


def looks_like_url(value: str) -> bool:
    """Return True if the text looks like a URL or path rather than a search term."""
    text = value.strip().lower()
    return (
        text.startswith(("http://", "https://", "www.", "skidspar.se", "/")) or text.count("/") >= 2
    )


def _facility_path_from_href(href: str) -> str | None:
    path = _path_of(href)
    if path is None:
        return None
    match = _FACILITY_PATH_RE.match(path.rstrip("/"))
    if match is None or match.group(1) in _RESERVED_FIRST_SEGMENTS:
        return None
    if path.rstrip("/").count("/") != 3:
        return None
    return f"/{match.group(1)}/{match.group(2)}/{match.group(3)}"


def parse_search(html: str) -> list[SearchResult]:
    """Parse the search page into facility results."""
    soup = _soup(html)
    results: dict[str, SearchResult] = {}
    headings = soup.find_all(["h2", "h3"])
    anchors: list[Tag] = [a for h in headings for a in h.find_all("a", href=True)]
    if not anchors:
        anchors = list(soup.find_all("a", href=True))
    for anchor in anchors:
        path = _facility_path_from_href(str(anchor["href"]))
        name = normalize_text(anchor.get_text(" "))
        if path is None or name is None or path in results:
            continue
        results[path] = SearchResult(name=name, path=path)
    return list(results.values())


def parse_search_data(text: str) -> list[SearchResult]:
    """Parse the ``.data`` (single fetch) response of the search page."""
    try:
        root = decode_text(text)
    except TurboStreamError as err:
        raise SkidsparParseError(str(err)) from err
    results: dict[str, SearchResult] = {}
    for route in root.values():
        data = _dict(_dict(route).get("data")) if isinstance(route, dict) else {}
        state = _dict(_dict(data.get("data")).get("dehydratedState"))
        queries = state.get("queries")
        for query in queries if isinstance(queries, list) else []:
            if not isinstance(query, dict):
                continue
            key = query.get("queryKey")
            if not isinstance(key, list) or "legacy-search-facility" not in key:
                continue
            found = _dict(_dict(query.get("state")).get("data")).get("facilities")
            for item in found if isinstance(found, list) else []:
                raw = _dict(item)
                name = _str(raw.get("name"))
                coded = _str(raw.get("coded_path"))
                path = _facility_path_from_href(f"/{coded}") if coded else None
                if name is not None and path is not None and path not in results:
                    results[path] = SearchResult(name=name, path=path)
    return list(results.values())


UNKNOWN_VALUES: Final = frozenset({"", "unknown", "none", "null"})


def _str(value: JsonValue) -> str | None:
    if value is None or isinstance(value, (dict, list)):
        return None
    return normalize_text(html_lib.unescape(str(value)))


def _int(value: JsonValue) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def _float(value: JsonValue) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.replace(",", "."))
        except ValueError:
            return None
    return None


def _bool(value: JsonValue) -> bool | None:
    return value if isinstance(value, bool) else None


def _quality(value: JsonValue) -> float | None:
    """Return a quality grade (an average, one decimal); 0 means not reported."""
    quality = _float(value)
    if quality is None or quality <= 0:
        return None
    return round(quality, 1)


def parse_timestamp(value: JsonValue, now: datetime) -> datetime | None:
    """Parse an ISO timestamp (or a Swedish date text) into an aware datetime."""
    text = _str(value)
    if text is None or text.lower() in UNKNOWN_VALUES:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return parse_swedish_datetime(text, now)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=now.tzinfo)
    return parsed.astimezone(now.tzinfo)


def _groomed_time(text: JsonValue, age_hours: JsonValue, now: datetime) -> datetime | None:
    """Return when a trail was groomed.

    The site gives an exact time, or only an age in whole hours in
    ``ageHoursOf*Grooming`` (the text then is a range such as ``1day`` = 12-48 h
    and is ignored). An age is counted back from ``now`` and is only accurate to
    about an hour.
    """
    exact = parse_timestamp(text, now)
    if exact is not None:
        return exact
    age = _float(age_hours)
    if age is None or age < 0:
        return None
    return now - timedelta(hours=age)


def _dict(value: JsonValue) -> dict[str, JsonValue]:
    return value if isinstance(value, dict) else {}


def _parse_trail(raw: dict[str, JsonValue], now: datetime) -> Trail | None:
    trail_id = _int(raw.get("id"))
    if trail_id is None:
        return None
    length = _float(raw.get("tracklength"))
    name = _str(raw.get("name"))
    if name is None:
        name = f"{length:g} km".replace(".", ",") if length is not None else f"Spår {trail_id}"
    status = _dict(raw.get("status"))
    props = _dict(raw.get("properties"))
    return Trail(
        trail_id=trail_id,
        name=name,
        length_km=length,
        active=raw.get("isActive") is not False,
        classic_quality=_quality(status.get("classicQuality")),
        skate_quality=_quality(status.get("skateQuality")),
        last_groomed_classic=_groomed_time(
            status.get("lastGroomedClassic"), status.get("ageHoursOfClassicGrooming"), now
        ),
        last_groomed_skate=_groomed_time(
            status.get("lastGroomedSkate"), status.get("ageHoursOfSkateGrooming"), now
        ),
        lit=_bool(props.get("islit")),
        artificial_snow=_bool(props.get("isartificialsnow")),
        classic=_bool(props.get("hastracksforclassic")),
        skate=_bool(props.get("hastracksforskate")),
        dogs_allowed=_bool(props.get("dogsallowed")),
        track_fee=_bool(props.get("hastrackfee")),
    )


def _parse_track_reports(value: JsonValue) -> tuple[TrackReport, ...]:
    items = value if isinstance(value, list) else []
    result: list[TrackReport] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        trail_id = _int(item.get("trackid"))
        if trail_id is None:
            continue
        classic = _float(item.get("classicTrackRating")) or None
        skate = _float(item.get("skateTrackRating")) or None
        result.append(
            TrackReport(
                trail_id,
                classic,
                skate,
                _int(item.get("classicTrackStatus")) or None,
                _int(item.get("skateTrackStatus")) or None,
            )
        )
    return tuple(result)


def _parse_report(raw: dict[str, JsonValue], now: datetime) -> Report | None:
    report_id = _int(raw.get("id"))
    if report_id is None:
        return None
    return Report(
        report_id=report_id,
        created=parse_timestamp(raw.get("created"), now),
        comment=_str(raw.get("comment")),
        grade=_int(raw.get("grade")),
        by_admin=raw.get("commentByAdmin") is True,
        likes=_int(raw.get("numLikes")),
        track_reports=_parse_track_reports(raw.get("trackReports")),
        unverified=raw.get("unverified") is True,
        automated=raw.get("automated") is True,
    )


def parse_facility(html: str, path: str, now: datetime) -> Facility:
    """Parse a facility page from its embedded turbo-stream data."""
    try:
        root = decode_page(html)
    except TurboStreamError as err:
        raise SkidsparParseError(str(err)) from err
    return _facility_from_root(root, path, now)


def parse_facility_data(text: str, path: str, now: datetime) -> Facility:
    """Parse the ``.data`` (single fetch) response of a facility page."""
    try:
        root = decode_text(text)
    except TurboStreamError as err:
        raise SkidsparParseError(str(err)) from err
    return _facility_from_root(root, path, now)


def _facility_from_root(root: dict[str, JsonValue], path: str, now: datetime) -> Facility:
    try:
        route = find_route(root, "facility")
    except TurboStreamError as err:
        raise SkidsparParseError(str(err)) from err
    data = _dict(route.get("data"))
    raw = _dict(data.get("facility"))
    name = _str(raw.get("name"))
    if name is None:
        raise SkidsparParseError("facility name missing")
    tracks = raw.get("tracks")
    trails = tuple(
        trail
        for item in (tracks if isinstance(tracks, list) else [])
        if isinstance(item, dict) and (trail := _parse_trail(item, now)) is not None
    )
    overview = _dict(raw.get("trackOverview"))
    comments = data.get("comments")
    reports = tuple(
        report
        for item in (comments if isinstance(comments, list) else [])
        if isinstance(item, dict) and (report := _parse_report(item, now)) is not None
    )
    return Facility(
        facility_id=_int(raw.get("id")),
        path=path,
        name=name,
        trails=trails,
        groomed_trails=_int(overview.get("numGroomedTacks")),
        news=_str(raw.get("notice")),
        reports=reports,
    )
