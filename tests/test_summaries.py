"""Tests for selection, scheduling and change detection."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.skidspar.models import (
    ChangeEvent,
    ChangeType,
    Facility,
    Report,
    SkidsparData,
    TrackReport,
    Trail,
)
from custom_components.skidspar.summaries import (
    bus_event_data,
    detect_changes,
    inactive_trail_names,
    interval_hours,
    is_dormant,
    is_quiet,
    keep_stable_times,
    missing_trails,
    new_trails,
    rating_label,
    report_attributes,
    select_trails,
    should_refresh,
    truncate_state,
)

TZ = ZoneInfo("Europe/Stockholm")
T1 = datetime(2026, 12, 5, 7, 30, tzinfo=TZ)
T2 = datetime(2026, 12, 6, 8, 0, tzinfo=TZ)


def _trail(
    trail_id: int,
    classic: int | None = None,
    skate: int | None = None,
    groomed: datetime | None = None,
) -> Trail:
    return Trail(trail_id, f"Spår {trail_id}", 5.0, True, classic, skate, groomed, None)


def _report(report_id: int, created: datetime | None = T1, comment: str | None = "Bra") -> Report:
    return Report(report_id, created, comment, 4, True, 0)


def _facility(
    trails: tuple[Trail, ...] = (),
    reports: tuple[Report, ...] = (),
) -> Facility:
    return Facility(1, "/a/b/c", "Testgården", trails, 0, None, reports)


def _data(facility: Facility, selected: tuple[int, ...] = (1, 2)) -> SkidsparData:
    return SkidsparData(facility, T1, select_trails(facility, selected), (), 1)


def test_select_and_missing_trails() -> None:
    """Only selected trails present on the page are kept."""
    facility = _facility((_trail(1), _trail(2), _trail(3)))
    assert set(select_trails(facility, [1, 3, 9])) == {1, 3}
    assert missing_trails(facility, [1, 2, 9, 7]) == [7, 9]


def test_latest_report_is_newest_and_handles_missing_dates() -> None:
    """The newest dated report wins, unless an undated report has a higher id."""
    facility = _facility(reports=(_report(1, T1), _report(2, T2), _report(0, None)))
    assert facility.latest_report is not None
    assert facility.latest_report.report_id == 2
    newer_undated = _facility(reports=(_report(1, T1), _report(2, T2), _report(3, None)))
    assert newer_undated.latest_report is not None
    assert newer_undated.latest_report.report_id == 3
    # Ids out of order: the date decides among dated reports.
    shuffled = _facility(reports=(_report(9, T1), _report(4, T2)))
    assert shuffled.latest_report is not None
    assert shuffled.latest_report.report_id == 4
    assert _facility().latest_report is None
    only_undated = _facility(reports=(_report(5, None), _report(6, None)))
    assert only_undated.latest_report is not None
    assert only_undated.latest_report.report_id == 6


def test_first_refresh_has_no_events() -> None:
    """Startup must not notify."""
    facility = _facility((_trail(1, 4, 3, T2),), (_report(9),))
    assert detect_changes(None, facility, select_trails(facility, [1])) == ()


def test_trail_groomed_and_status_events() -> None:
    """Grooming and a changed condition each give one event on the trail."""
    before = _data(_facility((_trail(1), _trail(2))))
    after = _facility((_trail(1, 4, 3, T2), _trail(2)))
    events = detect_changes(before, after, select_trails(after, [1, 2]))
    assert [(e.change, e.trail_id) for e in events] == [
        (ChangeType.GROOMED, 1),
        (ChangeType.STATUS_CHANGED, 1),
    ]
    assert events[0].attributes["last_groomed"] == T2.isoformat()
    assert events[1].attributes["classic_quality"] == 4
    assert events[1].attributes["previous_classic_quality"] is None


def test_no_event_when_unchanged_older_or_cleared() -> None:
    """Same values, an older time and cleared values give no events."""
    base = _facility((_trail(1, 4, 3, T2),), (_report(9),))
    before = _data(base, (1,))
    assert detect_changes(before, base, select_trails(base, [1])) == ()
    older = _facility((_trail(1, 4, 3, T1),), (_report(9),))
    assert detect_changes(before, older, select_trails(older, [1])) == ()
    cleared = _facility((_trail(1),), (_report(9),))
    assert detect_changes(before, cleared, select_trails(cleared, [1])) == ()


def test_unselected_trail_gives_no_event() -> None:
    """Trails that are not selected never fire events."""
    before = _data(_facility((_trail(1), _trail(2))), (1,))
    after = _facility((_trail(1), _trail(2, 5, 5, T2)))
    assert detect_changes(before, after, select_trails(after, [1])) == ()


def test_new_report_event() -> None:
    """A report with an unseen, higher id gives one event with its text."""
    before = _data(_facility(reports=(_report(10, T1, "Gammal"),)), ())
    after = _facility(reports=(_report(11, T2, "Nyspårat"), _report(10, T1, "Gammal")))
    (event,) = detect_changes(before, after, {})
    assert event.change is ChangeType.NEW_REPORT
    assert event.attributes["comment"] == "Nyspårat"
    assert event.attributes["report_id"] == 11
    assert event.attributes["new_reports"] == 1
    assert detect_changes(before, _facility(reports=(_report(10, T1, "Gammal"),)), {}) == ()


def test_report_event_after_empty_list_and_for_old_ids() -> None:
    """The first report ever fires; a re-listed old report does not."""
    empty = _data(_facility(), ())
    (event,) = detect_changes(empty, _facility(reports=(_report(5),)), {})
    assert event.change is ChangeType.NEW_REPORT
    before = _data(_facility(reports=(_report(10), _report(12))), ())
    assert detect_changes(before, _facility(reports=(_report(11), _report(12))), {}) == ()


def test_report_attributes_have_no_author() -> None:
    """Event attributes contain the report but no name."""
    attrs = report_attributes(_report(3, T2, "Hej"))
    assert attrs == {
        "report_id": 3,
        "created": T2.isoformat(),
        "comment": "Hej",
        "grade": 4,
        "by_admin": 1,
        "automated": 0,
        "unverified": 0,
        "report_trail_ids": None,
    }


def test_report_attributes_with_track_reports() -> None:
    """A report about one trail carries its ratings, several trails only the ids."""
    one = replace(_report(3), track_reports=(TrackReport(7, 2.5, None, 3, None),))
    attrs = report_attributes(one)
    assert attrs["report_trail_ids"] == "7"
    assert attrs["report_classic_rating"] == 2.5
    assert attrs["report_classic_rating_text"] == "Helt okej"
    assert attrs["report_classic_groomed"] == "+2 dagar"
    assert attrs["report_skate_rating"] is None
    assert attrs["report_skate_rating_text"] is None
    assert attrs["report_skate_groomed"] is None
    two = replace(_report(3), track_reports=(TrackReport(7, 3, None), TrackReport(8, 2, 2)))
    attrs = report_attributes(two)
    assert attrs["report_trail_ids"] == "7,8"
    assert "report_classic_rating" not in attrs


def test_truncate_state() -> None:
    """Long texts are shortened with an ellipsis."""
    assert truncate_state(None, 5) is None
    assert truncate_state("abc", 5) == "abc"
    assert truncate_state("abcdefgh", 5) == "abcd…"
    assert len(truncate_state("x" * 300, 255) or "") == 255


@pytest.mark.parametrize(
    ("hour", "minute", "interval", "expected"),
    [
        (5, 45, 60, False),
        (6, 0, 60, True),
        (6, 15, 60, False),
        (7, 0, 60, True),
        (21, 0, 60, True),
        (22, 0, 60, True),
        (22, 15, 60, False),
        (23, 0, 60, False),
        (0, 0, 60, False),
        (6, 30, 30, True),
        (6, 45, 30, False),
        (8, 0, 120, True),
        (9, 0, 120, False),
        (6, 45, 15, True),
    ],
)
def test_should_refresh_default_window(
    hour: int, minute: int, interval: int, expected: bool
) -> None:
    """Pages are fetched on the clock between 06:00 and 22:00."""
    now = datetime(2026, 12, 6, hour, minute, tzinfo=TZ)
    assert should_refresh(now, 6, 22, interval) is expected


def test_keep_stable_times_ignores_hour_jitter() -> None:
    """A time within an hour of the earlier one is kept; a bigger move is taken."""
    old = {1: _trail(1, groomed=T1)}
    jitter = {1: _trail(1, groomed=T1 + timedelta(minutes=50))}
    moved = {1: _trail(1, groomed=T2)}
    assert keep_stable_times(old, jitter)[1].last_groomed == T1
    assert keep_stable_times(old, moved)[1].last_groomed == T2
    assert keep_stable_times({}, moved)[1].last_groomed == T2


NOW = datetime(2026, 7, 1, 12, 0, tzinfo=TZ)


def test_is_dormant_when_nothing_happened_lately() -> None:
    """No grooming and no report within 14 days means off season."""
    old = NOW - timedelta(days=60)
    quiet = _facility((_trail(1, classic=3, groomed=old),), (_report(1, created=old),))
    assert is_dormant(quiet, NOW) is True
    assert is_dormant(_facility(), NOW) is True


def test_is_dormant_wakes_up_on_grooming_or_report() -> None:
    """Fresh grooming or a fresh report ends the dormant state."""
    old = NOW - timedelta(days=60)
    fresh = NOW - timedelta(days=2)
    groomed = _facility((_trail(1, groomed=fresh),), (_report(1, created=old),))
    reported = _facility((_trail(1, groomed=old),), (_report(2, created=fresh),))
    assert is_dormant(groomed, NOW) is False
    assert is_dormant(reported, NOW) is False


@pytest.mark.parametrize(
    ("hour", "minute", "expected"),
    [(6, 0, True), (7, 0, False), (14, 0, False), (22, 0, False)],
)
def test_should_refresh_dormant_once_a_day(hour: int, minute: int, expected: bool) -> None:
    """A dormant facility is fetched once a day, at the start hour."""
    now = datetime(2026, 7, 1, hour, minute, tzinfo=TZ)
    assert should_refresh(now, 6, 22, 60, dormant=True) is expected
    assert should_refresh(now, 6, 22, 60, dormant=False) is (minute == 0 and hour <= 22)


def test_is_quiet_after_two_days_without_activity() -> None:
    """Quiet after 48 h; fresh grooming or a fresh report ends it; dormant is stricter."""
    three_days = NOW - timedelta(days=3)
    one_day = NOW - timedelta(days=1)
    quiet = _facility((_trail(1, groomed=three_days),), (_report(1, created=three_days),))
    assert is_quiet(quiet, NOW) is True
    assert is_dormant(quiet, NOW) is False
    assert is_quiet(_facility((_trail(1, groomed=one_day),)), NOW) is False
    assert is_quiet(_facility(reports=(_report(2, created=one_day),)), NOW) is False


@pytest.mark.parametrize(
    ("hour", "interval", "expected"),
    [(6, 60, True), (9, 60, False), (12, 60, False), (18, 60, True), (7, 240, False)],
)
def test_should_refresh_quiet_spell(hour: int, interval: int, expected: bool) -> None:
    """After a quiet spell the interval is at least twelve hours (06:00 and 18:00)."""
    now = datetime(2026, 12, 6, hour, 0, tzinfo=TZ)
    assert should_refresh(now, 6, 22, interval, quiet=True) is expected


def test_bus_event_data_for_trail_and_facility() -> None:
    """The bus payload names the facility and trail and carries the attributes."""
    trail = _trail(1, classic=3)
    facility = _facility((trail,))
    groomed = ChangeEvent(ChangeType.GROOMED, 1, {"last_groomed": "2026-12-06T07:00:00+01:00"})
    data = bus_event_data(groomed, facility, {1: trail})
    assert data == {
        "change": "groomed",
        "facility": "Testgården",
        "facility_path": "/a/b/c",
        "facility_id": 1,
        "trail_id": 1,
        "trail_name": "Spår 1 (5 km)",
        "last_groomed": "2026-12-06T07:00:00+01:00",
    }
    report = ChangeEvent(ChangeType.NEW_REPORT, None, {"comment": "Fint", "new_reports": 1})
    data = bus_event_data(report, facility, {1: trail})
    assert data["trail_id"] is None
    assert data["trail_name"] is None
    assert data["comment"] == "Fint"
    assert "author" not in data
    assert "report_trail_names" not in data
    about = ChangeEvent(ChangeType.NEW_REPORT, None, {"report_trail_ids": "1,99"})
    assert bus_event_data(about, facility, {1: trail})["report_trail_names"] == "Spår 1 (5 km)"
    # A report about a trail on the page that is not followed still gets its name.
    other = _trail(2)
    both = _facility((trail, other))
    about_other = ChangeEvent(ChangeType.NEW_REPORT, None, {"report_trail_ids": "2"})
    assert bus_event_data(about_other, both, {1: trail})["report_trail_names"] == "Spår 2 (5 km)"


@pytest.mark.parametrize(
    ("minutes", "hours"),
    [(15, 1), (60, 1), (90, 2), (360, 6), (1080, 18), (5000, 18)],
)
def test_interval_hours_is_clamped(minutes: int, hours: int) -> None:
    """Stored minutes map to whole hours between 1 and 18."""
    assert interval_hours(minutes) == hours


def test_report_flags_are_in_the_attributes() -> None:
    """Automated and unverified reports can be told apart in automations."""
    attrs = report_attributes(replace(_report(4), automated=True, unverified=True))
    assert attrs["automated"] == 1
    assert attrs["unverified"] == 1


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        (0, None),
        (0.2, "Inte bra"),
        (2.5, "Helt okej"),
        (3.2, "Ganska bra"),
        (3.3, "Bra"),
        (3.25, "Bra"),
        (3.75, "Riktigt bra"),
        (5.0, "Kan inte bli bättre"),
    ],
)
def test_rating_label_rounds_to_the_nearest_half_star(
    value: float | None, expected: str | None
) -> None:
    """An average rating gets the word of the nearest half star."""
    assert rating_label(value) == expected


@pytest.mark.parametrize(
    ("hour", "expected"),
    [(21, False), (22, True), (23, False), (0, True), (2, True), (4, True), (6, True), (8, False)],
)
def test_should_refresh_window_over_midnight(hour: int, expected: bool) -> None:
    """An end hour before the start hour runs over midnight (22-06, every 2 h)."""
    now = datetime(2026, 12, 6, hour, 0, tzinfo=TZ)
    assert should_refresh(now, 22, 6, 120) is expected


def test_should_refresh_dormant_window_over_midnight() -> None:
    """A dormant facility with a window over midnight is fetched at the start hour."""
    assert should_refresh(datetime(2026, 7, 1, 22, 0, tzinfo=TZ), 22, 6, 60, dormant=True)
    assert not should_refresh(datetime(2026, 7, 1, 2, 0, tzinfo=TZ), 22, 6, 60, dormant=True)


def test_new_trails_are_active_unknown_and_not_followed() -> None:
    """Only active trails that are neither known nor followed count as new."""
    inactive = replace(_trail(4), active=False)
    facility = _facility((_trail(1), _trail(2), _trail(3), inactive))
    assert [t.trail_id for t in new_trails(facility, {"1"}, [2])] == [3]
    assert new_trails(facility, {"1", "3"}, [2]) == []


@pytest.mark.parametrize(
    ("start", "end"),
    [(0, 24), (24, 0)],
)
def test_should_refresh_whole_day_window(start: int, end: int) -> None:
    """0-24 is the whole day: every interval step is fetched, not only midnight."""
    hits = [
        h
        for h in range(24)
        if should_refresh(datetime(2026, 12, 6, h, 0, tzinfo=TZ), start, end, 360)
    ]
    assert hits == [0, 6, 12, 18]


def test_inactive_trail_names() -> None:
    """Inactive trails are listed by name; a dash when every trail is active."""
    closed = replace(_trail(2), active=False)
    assert inactive_trail_names(_facility((_trail(1), closed))) == "Spår 2 (5 km)"
    assert inactive_trail_names(_facility((_trail(1),))) == "–"
