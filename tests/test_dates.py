"""Tests for Swedish date parsing."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.skidspar.dates import normalize_text, parse_swedish_datetime

TZ = ZoneInfo("Europe/Stockholm")
NOW = datetime(2026, 12, 6, 14, 30, tzinfo=TZ)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-12-05 07:30", datetime(2026, 12, 5, 7, 30, tzinfo=TZ)),
        ("2026-12-05", datetime(2026, 12, 5, 0, 0, tzinfo=TZ)),
        ("2026-12-05T07:30", datetime(2026, 12, 5, 7, 30, tzinfo=TZ)),
        ("idag 08:15", datetime(2026, 12, 6, 8, 15, tzinfo=TZ)),
        ("I dag kl. 08.15", datetime(2026, 12, 6, 8, 15, tzinfo=TZ)),
        ("igår 17:00", datetime(2026, 12, 5, 17, 0, tzinfo=TZ)),
        ("i förrgår", datetime(2026, 12, 4, 0, 0, tzinfo=TZ)),
        ("5 dec 14:30", datetime(2026, 12, 5, 14, 30, tzinfo=TZ)),
        ("5 december 2025", datetime(2025, 12, 5, 0, 0, tzinfo=TZ)),
        ("lör 5 dec. kl 14.30", datetime(2026, 12, 5, 14, 30, tzinfo=TZ)),
        ("5/12 14:30", datetime(2026, 12, 5, 14, 30, tzinfo=TZ)),
        ("5/12-26", datetime(2026, 12, 5, 0, 0, tzinfo=TZ)),
        ("3 timmar sedan", datetime(2026, 12, 6, 11, 30, tzinfo=TZ)),
        ("för en timme sedan", datetime(2026, 12, 6, 13, 30, tzinfo=TZ)),
        ("2 dagar sedan", datetime(2026, 12, 4, 14, 30, tzinfo=TZ)),
        ("Senast spårat: 2026-12-05 07:30", datetime(2026, 12, 5, 7, 30, tzinfo=TZ)),
    ],
)
def test_parse_known_formats(text: str, expected: datetime) -> None:
    """Known formats parse to aware datetimes in the site timezone."""
    assert parse_swedish_datetime(text, NOW) == expected


def test_date_without_year_in_future_is_last_season() -> None:
    """A day-month later than today belongs to the previous year."""
    assert parse_swedish_datetime("20 mar", NOW) == datetime(2026, 3, 20, tzinfo=TZ)
    january = datetime(2027, 1, 2, 9, 0, tzinfo=TZ)
    assert parse_swedish_datetime("30 dec 10:00", january) == datetime(
        2026, 12, 30, 10, 0, tzinfo=TZ
    )


@pytest.mark.parametrize(
    "text", [None, "", "  ", "---", "–", "okänt", "hej", "32 dec", "5 xyz", "2026-13-01"]
)
def test_unparseable_returns_none(text: str | None) -> None:
    """Empty, placeholder and invalid values give None."""
    assert parse_swedish_datetime(text, NOW) is None


def test_requires_aware_now() -> None:
    """A naive reference time is a programming error."""
    with pytest.raises(ValueError, match="aware"):
        parse_swedish_datetime("idag 08:00", datetime(2026, 12, 6, 12, 0))


def test_normalize_text() -> None:
    """Whitespace collapses and placeholders become None."""
    assert normalize_text("  a \n b ") == "a b"
    assert normalize_text("---") is None
    assert normalize_text(None) is None
