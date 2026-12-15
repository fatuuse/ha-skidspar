"""Tests for the page parsers."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from zoneinfo import ZoneInfo

from conftest import load_fixture
import pytest

from custom_components.skidspar.models import TrackReport
from custom_components.skidspar.parser import (
    InvalidFacilityUrlError,
    SkidsparParseError,
    _parse_report,
    _parse_trail,
    looks_like_url,
    normalize_facility_path,
    parse_facility,
    parse_facility_data,
    parse_search,
    parse_search_data,
    parse_timestamp,
)

TZ = ZoneInfo("Europe/Stockholm")
NOW = datetime(2026, 12, 6, 18, 40, tzinfo=TZ)
PATH = "/stockholm/nacka/testgarden"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://www.skidspar.se/stockholm/nacka/testgarden", PATH),
        ("https://www.skidspar.se/stockholm/nacka/testgarden/", PATH),
        ("https://www.skidspar.se/stockholm/nacka/testgarden/spar/101", PATH),
        ("https://skidspar.se/stockholm/nacka/testgarden/rapporter?x=1", PATH),
        ("www.skidspar.se/Stockholm/Nacka/Testgarden", PATH),
        ("/stockholm/nacka/testgarden", PATH),
        ("stockholm/nacka/testgarden", PATH),
    ],
)
def test_normalize_facility_path(value: str, expected: str) -> None:
    """URLs and paths normalize to the facility path."""
    assert normalize_facility_path(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        "https://example.com/stockholm/nacka/testgarden",
        "https://www.skidspar.se/stockholm/nacka",
        "https://www.skidspar.se/om-skidspar/om-oss/x",
        "https://www.skidspar.se/",
    ],
)
def test_normalize_facility_path_invalid(value: str) -> None:
    """Other hosts, short paths and reserved sections are rejected."""
    with pytest.raises(InvalidFacilityUrlError):
        normalize_facility_path(value)


def test_looks_like_url() -> None:
    """Search terms are told apart from links."""
    assert looks_like_url("https://www.skidspar.se/a/b/c")
    assert looks_like_url("stockholm/nacka/testgarden")
    assert not looks_like_url("Hellasgården")
    assert not looks_like_url("ingarö golf")


def test_parse_search() -> None:
    """Results come from headings, deduplicated, reserved paths skipped."""
    results = parse_search(load_fixture("search.html"))
    assert [(r.name, r.path) for r in results] == [
        ("Testgården", PATH),
        ("Testbanan", "/stockholm/varmdo/testbanan"),
    ]
    assert results[1].county == "stockholm"
    assert results[1].municipality == "varmdo"


def test_parse_search_empty() -> None:
    """No result headings give an empty list."""
    assert parse_search(load_fixture("search_empty.html")) == []


def test_parse_facility_quiet() -> None:
    """A facility with no grooming data yet."""
    facility = parse_facility(load_fixture("facility_quiet.html"), PATH, NOW)
    assert (facility.facility_id, facility.name) == (454, "Testgården")
    assert [t.trail_id for t in facility.trails] == [101, 102, 103]
    first, second, third = facility.trails
    assert first.name == "0,8 km"
    assert first.length_km == 0.8
    assert (first.classic_quality, first.skate_quality) == (None, None)
    assert first.last_groomed is None
    assert (first.lit, first.artificial_snow, first.dogs_allowed) == (False, True, True)
    assert second.name == "Gula spåret"
    assert second.lit is True
    assert third.active is False
    assert facility.news == "Testmeddelande."
    assert facility.groomed_trails == 0


def test_parse_facility_groomed() -> None:
    """Grooming times, qualities and reports are parsed."""
    facility = parse_facility(load_fixture("facility_groomed.html"), PATH, NOW)
    first, second, third = facility.trails
    assert first.classic_quality == 4
    assert first.skate_quality == 3
    assert first.last_groomed_classic == datetime(2026, 12, 6, 7, 30, tzinfo=TZ)
    assert first.last_groomed_skate == datetime(2026, 12, 6, 7, 45, tzinfo=TZ)
    assert first.last_groomed == first.last_groomed_skate
    assert second.last_groomed_skate is None
    assert second.last_groomed == datetime(2026, 12, 5, 21, 0, tzinfo=TZ)
    assert third.last_groomed is None
    assert facility.groomed_trails == 2
    assert facility.news is None


def test_reports_are_unescaped_and_anonymous() -> None:
    """HTML entities are decoded; the author name is not kept."""
    facility = parse_facility(load_fixture("facility_groomed.html"), PATH, NOW)
    assert [r.report_id for r in facility.reports] == [901, 900]
    latest = facility.latest_report
    assert latest is not None
    assert latest.report_id == 901
    assert latest.comment == "Spårat i morse, <bra> spår & fint före."
    assert latest.created == datetime(2026, 12, 6, 17, 30, tzinfo=TZ)
    assert (latest.grade, latest.by_admin, latest.likes) == (4, False, 1)
    assert "Testsson" not in repr(facility)


def test_parse_facility_without_trails() -> None:
    """A page with no tracks parses to an empty trail list."""
    facility = parse_facility(load_fixture("facility_nodata.html"), PATH, NOW)
    assert facility.trails == ()
    assert facility.reports == ()
    assert facility.latest_report is None


def test_parse_facility_invalid() -> None:
    """A page without embedded data raises."""
    with pytest.raises(SkidsparParseError):
        parse_facility(load_fixture("not_a_facility.html"), PATH, NOW)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-12-06T06:30:00.000Z", datetime(2026, 12, 6, 7, 30, tzinfo=TZ)),
        ("2026-12-06T06:30:00+01:00", datetime(2026, 12, 6, 6, 30, tzinfo=TZ)),
        ("2026-12-06T06:30:00", datetime(2026, 12, 6, 6, 30, tzinfo=TZ)),
        ("unknown", None),
        ("", None),
        (None, None),
        ("idag 08:15", datetime(2026, 12, 6, 8, 15, tzinfo=TZ)),
        ("nonsense", None),
    ],
)
def test_parse_timestamp(value: str | None, expected: datetime | None) -> None:
    """ISO values (UTC "Z" included) and Swedish text parse to local time."""
    assert parse_timestamp(value, NOW) == expected


@pytest.mark.parametrize("name", ["facility_quiet", "facility_groomed"])
def test_data_response_matches_page(name: str) -> None:
    """The ``.data`` response parses to the same facility as the HTML page."""
    from_page = parse_facility(load_fixture(f"{name}.html"), PATH, NOW)
    from_data = parse_facility_data(load_fixture(f"{name}.data"), PATH, NOW)
    assert from_data == from_page


def test_parse_facility_data_invalid() -> None:
    """Broken or unrelated ``.data`` text raises SkidsparParseError."""
    for text in ("", "not json", "[]", '[{"_1":2},"a","b"]'):
        with pytest.raises(SkidsparParseError):
            parse_facility_data(text, PATH, NOW)


def _encode_stream(obj: object) -> str:
    """Encode a value as a flat turbo-stream array (test helper)."""
    flat: list[object] = []

    def add(value: object) -> int:
        index = len(flat)
        flat.append(None)
        if isinstance(value, dict):
            flat[index] = {f"_{add(key)}": add(item) for key, item in value.items()}
        elif isinstance(value, list):
            flat[index] = [add(item) for item in value]
        else:
            flat[index] = value
        return index

    add(obj)
    return json.dumps(flat)


def test_parse_search_data() -> None:
    """Facilities come from the search query, deduplicated; bad entries are skipped."""
    facilities = [
        {"name": "Testgården", "coded_path": "stockholm/nacka/testgarden"},
        {"name": "Testgården", "coded_path": "stockholm/nacka/testgarden"},
        {"name": "Testbanan", "coded_path": "stockholm/varmdo/testbanan"},
        {"name": "Utan sökväg", "coded_path": None},
    ]
    stream = {
        "root": {"data": {}},
        "routes/search": {
            "data": {
                "data": {
                    "dehydratedState": {
                        "queries": [
                            {
                                "queryKey": ["legacy-search-facility", {"q": "test"}],
                                "state": {"data": {"facilities": facilities}},
                            }
                        ]
                    }
                }
            }
        },
    }
    results = parse_search_data(_encode_stream(stream))
    assert [(r.name, r.path) for r in results] == [
        ("Testgården", PATH),
        ("Testbanan", "/stockholm/varmdo/testbanan"),
    ]


def test_parse_search_data_without_results_or_invalid() -> None:
    """A response without the search query gives no results; junk raises."""
    assert parse_search_data(_encode_stream({"root": {"data": {}}})) == []
    with pytest.raises(SkidsparParseError):
        parse_search_data("inte turbo-stream")


def _trail_raw(status: dict[str, object]) -> dict[str, object]:
    return {"id": 7, "name": "Spår", "tracklength": 2.8, "isActive": True, "status": status}


def test_trail_status_with_average_quality_and_age() -> None:
    """Real values: a decimal grade and a grooming age in whole hours."""
    trail = _parse_trail(
        _trail_raw(
            {
                "classicQuality": 3.5449568365592032,
                "lastGroomedClassic": "1day",
                "ageHoursOfClassicGrooming": 20,
                "lastGroomedSkate": "1day",
                "ageHoursOfSkateGrooming": 20,
                "skateQuality": None,
            }
        ),
        NOW,
    )
    assert trail is not None
    assert trail.classic_quality == 3.5
    assert trail.skate_quality is None
    assert trail.last_groomed_classic == NOW - timedelta(hours=20)


@pytest.mark.parametrize(
    ("text", "age", "expected_hours"),
    [
        ("unknown", None, None),
        ("1day", None, None),
        ("1day", 20, 20),
        ("2026-12-06T10:00:00.000Z", 5, None),
        ("soon", None, None),
    ],
)
def test_trail_groomed_time(text: str, age: int | None, expected_hours: int | None) -> None:
    """Exact time wins, then the age in hours; a range text alone gives nothing."""
    trail = _parse_trail(
        _trail_raw({"lastGroomedClassic": text, "ageHoursOfClassicGrooming": age}), NOW
    )
    assert trail is not None
    if expected_hours is not None:
        assert trail.last_groomed_classic == NOW - timedelta(hours=expected_hours)
    elif text.startswith("2026"):
        assert trail.last_groomed_classic == datetime(2026, 12, 6, 11, 0, tzinfo=TZ)
    else:
        assert trail.last_groomed_classic is None


def test_track_reports_are_parsed() -> None:
    """A rating of 0 means "no rating"; flags default to false."""
    raw = {
        "id": 5,
        "comment": "Fint",
        "unverified": True,
        "trackReports": [
            {
                "trackid": 7693,
                "classicTrackRating": 2.5,
                "classicTrackStatus": 3,
                "skateTrackRating": 0,
            },
            {"classicTrackRating": 2},
            "skräp",
        ],
    }
    report = _parse_report(raw, NOW)
    assert report is not None
    assert report.track_reports == (TrackReport(7693, 2.5, None, 3, None),)
    assert report.unverified is True
    assert report.automated is False
    plain = _parse_report({"id": 6}, NOW)
    assert plain is not None
    assert plain.track_reports == ()
