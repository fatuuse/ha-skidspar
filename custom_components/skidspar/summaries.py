"""Pure functions that select and compare parsed data (no Home Assistant imports)."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import replace
from datetime import datetime, timedelta
import math
from typing import Final

from .const import (
    DORMANT_AFTER_DAYS,
    DORMANT_INTERVAL_MIN,
    MAX_SCAN_INTERVAL_H,
    MIN_SCAN_INTERVAL_H,
    QUIET_AFTER_HOURS,
    QUIET_INTERVAL_MIN,
    TRACK_RATING_LABELS,
    TRACK_STATUS_LABELS,
)
from .models import ChangeEvent, ChangeType, Facility, Report, SkidsparData, Trail

# A grooming time derived from a whole-hour age is only accurate to an hour.


def select_trails(facility: Facility, selected: Iterable[int]) -> dict[int, Trail]:
    """Return the selected trails that are listed on the facility page."""
    wanted = set(selected)
    return {t.trail_id: t for t in facility.trails if t.trail_id in wanted}


def missing_trails(facility: Facility, selected: Iterable[int]) -> list[int]:
    """Return selected trail ids that are no longer listed on the facility page."""
    present = {trail.trail_id for trail in facility.trails}
    return sorted(trail_id for trail_id in selected if trail_id not in present)


def new_trails(
    facility: Facility, known: Collection[str], selected: Collection[int]
) -> list[Trail]:
    """Return active trails that are on the page but neither known nor followed."""
    chosen = {str(t) for t in selected}
    return [
        t
        for t in facility.trails
        if t.active and str(t.trail_id) not in known and str(t.trail_id) not in chosen
    ]


def interval_hours(minutes: int) -> int:
    """Return a stored interval in minutes as whole hours for the options slider."""
    return min(MAX_SCAN_INTERVAL_H, max(MIN_SCAN_INTERVAL_H, round(minutes / 60)))


def _has_activity_since(facility: Facility, limit: datetime) -> bool:
    """Return True if a trail was groomed or a report written since ``limit``."""
    if any(t.last_groomed and t.last_groomed >= limit for t in facility.trails):
        return True
    return any(r.created and r.created >= limit for r in facility.reports)


def is_quiet(facility: Facility, now: datetime) -> bool:
    """Return True when nothing was groomed or reported for ``QUIET_AFTER_HOURS``."""
    return not _has_activity_since(facility, now - timedelta(hours=QUIET_AFTER_HOURS))


def is_dormant(facility: Facility, now: datetime) -> bool:
    """Return True when nothing happened for ``DORMANT_AFTER_DAYS`` (off season).

    Ratings are ignored, since they can outlive the season.
    """
    return not _has_activity_since(facility, now - timedelta(days=DORMANT_AFTER_DAYS))


def should_refresh(
    now: datetime,
    start_hour: int,
    end_hour: int,
    interval_min: int,
    *,
    quiet: bool = False,
    dormant: bool = False,
) -> bool:
    """Return True if the facility page should be fetched at this clock time.

    Runs at ``start_hour:00`` and every ``interval_min`` minutes after it,
    up to and including ``end_hour:00``. An end hour before the start hour
    is a window over midnight (for example 22-06). After a quiet spell the interval is at
    least ``QUIET_INTERVAL_MIN``; a dormant facility is fetched once a day.
    """
    if dormant:
        interval_min = max(interval_min, DORMANT_INTERVAL_MIN)
    elif quiet:
        interval_min = max(interval_min, QUIET_INTERVAL_MIN)
    day = 24 * 60
    elapsed = (now.hour * 60 + now.minute - start_hour * 60) % day
    # 0-24 (and 24-0) is the whole day, not an empty window.
    span = (end_hour - start_hour) * 60 % day or day
    if elapsed > span:
        return False
    return elapsed % max(interval_min, 1) == 0


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def report_attributes(report: Report) -> dict[str, str | int | float | None]:
    """Return event/state attributes for a report (no author names)."""
    return {
        "report_id": report.report_id,
        "created": _iso(report.created),
        "comment": report.comment,
        "grade": report.grade,
        "by_admin": int(report.by_admin),
        "automated": int(report.automated),
        "unverified": int(report.unverified),
        "report_trail_ids": ",".join(str(tr.trail_id) for tr in report.track_reports) or None,
        **_single_rating(report),
    }


def _single_rating(report: Report) -> dict[str, str | int | float | None]:
    """Return the ratings of a report that concerns exactly one trail."""
    if len(report.track_reports) != 1:
        return {}
    only = report.track_reports[0]
    return {
        "report_classic_rating": only.classic_rating,
        "report_classic_rating_text": _rating_text(only.classic_rating),
        "report_skate_rating": only.skate_rating,
        "report_skate_rating_text": _rating_text(only.skate_rating),
        "report_classic_groomed": _status_text(only.classic_status),
        "report_skate_groomed": _status_text(only.skate_status),
    }


def _rating_text(value: float | None) -> str | None:
    return TRACK_RATING_LABELS.get(value) if value is not None else None


def rating_label(value: float | None) -> str | None:
    """Return the site's word for an average rating, rounded to the nearest half star."""
    if value is None or value <= 0:
        return None
    # Half up (3.25 -> 3.5), not Python's round-half-to-even.
    return TRACK_RATING_LABELS.get(min(max(math.floor(value * 2 + 0.5) / 2, 0.5), 5.0))


def _status_text(value: int | None) -> str | None:
    return TRACK_STATUS_LABELS.get(value) if value is not None else None


APPROXIMATE_STEP: Final = timedelta(hours=1)


def _is_newer(new: datetime | None, old: datetime | None, step: timedelta) -> bool:
    if new is None:
        return False
    return old is None or new - old >= step


def _trail_events(previous: Mapping[int, Trail], trails: Mapping[int, Trail]) -> list[ChangeEvent]:
    events: list[ChangeEvent] = []
    for trail_id, trail in trails.items():
        old = previous.get(trail_id)
        if old is None:
            continue
        if _is_newer(trail.last_groomed, old.last_groomed, timedelta(minutes=1)):
            events.append(
                ChangeEvent(
                    change=ChangeType.GROOMED,
                    trail_id=trail_id,
                    attributes={
                        "last_groomed": _iso(trail.last_groomed),
                        "last_groomed_classic": _iso(trail.last_groomed_classic),
                        "last_groomed_skate": _iso(trail.last_groomed_skate),
                    },
                )
            )
        new_status = (trail.classic_quality, trail.skate_quality)
        if new_status != (old.classic_quality, old.skate_quality) and any(
            q is not None for q in new_status
        ):
            events.append(
                ChangeEvent(
                    change=ChangeType.STATUS_CHANGED,
                    trail_id=trail_id,
                    attributes={
                        "classic_quality": trail.classic_quality,
                        "skate_quality": trail.skate_quality,
                        "previous_classic_quality": old.classic_quality,
                        "previous_skate_quality": old.skate_quality,
                    },
                )
            )
    return events


def keep_stable_times(
    previous: Mapping[int, Trail], trails: Mapping[int, Trail]
) -> dict[int, Trail]:
    """Keep the earlier grooming time when the new one differs by under an hour.

    A time derived from a whole-hour age jitters by up to an hour between
    refreshes, which would otherwise change the sensor and look like grooming.
    """
    stable: dict[int, Trail] = {}
    for trail_id, trail in trails.items():
        old = previous.get(trail_id)
        stable[trail_id] = (
            trail
            if old is None
            else replace(
                trail,
                last_groomed_classic=_stable(old.last_groomed_classic, trail.last_groomed_classic),
                last_groomed_skate=_stable(old.last_groomed_skate, trail.last_groomed_skate),
            )
        )
    return stable


def _stable(old: datetime | None, new: datetime | None) -> datetime | None:
    if old is not None and new is not None and abs(new - old) < APPROXIMATE_STEP:
        return old
    return new


def detect_changes(
    previous: SkidsparData | None, facility: Facility, trails: Mapping[int, Trail]
) -> tuple[ChangeEvent, ...]:
    """Compare two refreshes and return the changes worth an event.

    The first refresh never produces events, so a restart does not notify.
    """
    if previous is None:
        return ()
    events = _trail_events(previous.trails, trails)

    old_facility = previous.facility

    known = {report.report_id for report in old_facility.reports}
    latest = facility.latest_report
    if (
        latest is not None
        and latest.report_id not in known
        and latest.report_id > max(known, default=0)
    ):
        new_count = sum(1 for report in facility.reports if report.report_id not in known)
        events.append(
            ChangeEvent(
                change=ChangeType.NEW_REPORT,
                trail_id=None,
                attributes={**report_attributes(latest), "new_reports": new_count},
            )
        )
    return tuple(events)


def bus_event_data(
    event: ChangeEvent, facility: Facility, trails: Mapping[int, Trail]
) -> dict[str, str | int | float | None]:
    """Return the payload of the ``skidspar_update`` bus event (no author names)."""
    trail = trails.get(event.trail_id) if event.trail_id is not None else None
    names = _report_trail_names(event, {t.trail_id: t for t in facility.trails})
    return {
        "change": str(event.change),
        "facility": facility.name,
        "facility_path": facility.path,
        "facility_id": facility.facility_id,
        "trail_id": event.trail_id,
        "trail_name": trail.display_name if trail else None,
        **event.attributes,
        **({"report_trail_names": names} if names else {}),
    }


def _report_trail_names(event: ChangeEvent, trails: Mapping[int, Trail]) -> str | None:
    """Return the names of the trails a new report concerns."""
    raw = event.attributes.get("report_trail_ids")
    if event.change is not ChangeType.NEW_REPORT or not isinstance(raw, str):
        return None
    names = [trails[int(i)].display_name for i in raw.split(",") if int(i) in trails]
    return ", ".join(names) or None


def inactive_trail_names(facility: Facility) -> str:
    """Return the names of the trails that are not active, or a dash when all are."""
    return ", ".join(t.display_name for t in facility.trails if not t.active) or "–"


def truncate_state(value: str | None, limit: int) -> str | None:
    """Shorten a text to fit a sensor state."""
    if value is None or len(value) <= limit:
        return value
    return f"{value[: limit - 1].rstrip()}…"
