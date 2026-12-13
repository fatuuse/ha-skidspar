"""Tests for the data models."""

from __future__ import annotations

import pytest

from custom_components.skidspar.models import Trail


def _trail(name: str, length: float | None) -> Trail:
    return Trail(1, name, length, True, None, None, None, None)


@pytest.mark.parametrize(
    ("name", "length", "expected"),
    [
        ("Konstsnöspår", 2.5, "Konstsnöspår (2,5 km)"),
        ("Konstsnöspår", 5.0, "Konstsnöspår (5 km)"),
        ("2,5 km", 2.5, "2,5 km"),
        ("Elljusspår 2.5 km", 2.5, "Elljusspår 2.5 km"),
        ("Konstsnöspår", None, "Konstsnöspår"),
    ],
)
def test_display_name_includes_the_length(name: str, length: float | None, expected: str) -> None:
    """The length is added to the name unless the name already has it."""
    assert _trail(name, length).display_name == expected
