"""Tests for the turbo-stream decoder."""

from __future__ import annotations

import json

from conftest import load_fixture
import pytest

from custom_components.skidspar.turbo_stream import (
    TurboStreamError,
    decode,
    decode_page,
    decode_text,
    extract_payload,
    find_route,
    rendered_at_ms,
)


def test_decode_objects_lists_and_shared_values() -> None:
    """Keys and values are indexes into the flat array; null is -5."""
    flat = [{"_1": 2, "_3": -5, "_4": 5}, "a", [5, 6, 5], "b", "c", "x", 7]
    assert decode(flat) == {"a": ["x", 7, "x"], "b": None, "c": "x"}


def test_decode_typed_value_and_special_constants() -> None:
    """Typed values keep their payload; undefined and holes become None."""
    flat = [
        {"_1": 2, "_3": -7, "_4": 5},
        "d",
        ["D", "2026-01-01T00:00:00.000Z"],
        "u",
        "z",
        [-1, -5],
    ]
    assert decode(flat) == {"d": "2026-01-01T00:00:00.000Z", "u": None, "z": [None, None]}


def test_decode_reference_out_of_range() -> None:
    """A bad reference is an error, not an IndexError."""
    with pytest.raises(TurboStreamError):
        decode([{"_1": 99}, "k"])


def test_extract_payload_and_decode_page() -> None:
    """The page's enqueue call is found and decoded."""
    html = load_fixture("facility_quiet.html")
    assert extract_payload(html).startswith("[")
    root = decode_page(html)
    route = find_route(root, "facility")
    assert route["data"]["facility"]["name"] == "Testgården"
    assert route["data"]["comments"][0]["comment"].startswith("Ca 800 m")


def test_rendered_at_ms() -> None:
    """The server render time comes from the dehydrated query."""
    route = find_route(decode_page(load_fixture("facility_quiet.html")), "facility")
    assert rendered_at_ms(route) == 1796576400000
    assert rendered_at_ms({}) is None


def test_missing_data_raises() -> None:
    """Pages without embedded data raise."""
    with pytest.raises(TurboStreamError):
        extract_payload(load_fixture("not_a_facility.html"))
    with pytest.raises(TurboStreamError):
        find_route({"loaderData": {"a": {"data": {"other": {}}}}}, "facility")
    with pytest.raises(TurboStreamError):
        find_route({}, "facility")


def test_invalid_stream_json() -> None:
    """Broken stream JSON is reported as TurboStreamError."""
    html = "streamController.enqueue(" + json.dumps("not json") + ");"
    with pytest.raises(TurboStreamError):
        decode_page(html)
    html = "streamController.enqueue(" + json.dumps("[]") + ");"
    with pytest.raises(TurboStreamError):
        decode_page(html)


def test_single_fetch_layout() -> None:
    """A ``.data`` response has routes at the top level, wrapped in ``data``."""
    root = decode_text(load_fixture("facility_quiet.data"))
    assert "loaderData" not in root
    route = find_route(root, "facility")
    assert route["data"]["facility"]["name"] == "Testgården"
    assert rendered_at_ms(route) == 1796576400000


def test_both_layouts_give_the_same_data() -> None:
    """HTML and ``.data`` decode to the same route data."""
    html_route = find_route(decode_page(load_fixture("facility_groomed.html")), "facility")
    data_route = find_route(decode_text(load_fixture("facility_groomed.data")), "facility")
    assert html_route["data"] == data_route["data"]
