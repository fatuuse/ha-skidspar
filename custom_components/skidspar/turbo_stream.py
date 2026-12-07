"""Decode React Router turbo-stream data embedded in skidspar.se pages.

The site renders pages with React Router. The loader data for a page is
embedded as a turbo-stream: a flat JSON array where objects and lists refer
to other entries by index. This module extracts and decodes it. It has no
Home Assistant imports.
"""

from __future__ import annotations

import json
import re
from typing import Final

_ENQUEUE_RE: Final = re.compile(r"streamController\.enqueue\(")

# turbo-stream constants for special values.
_SPECIAL: Final[dict[int, object]] = {
    -1: None,  # hole
    -2: None,  # NaN
    -3: None,  # -Infinity
    -4: 0.0,  # -0
    -5: None,  # null
    -6: None,  # Infinity
    -7: None,  # undefined
}

JsonValue = None | bool | int | float | str | list["JsonValue"] | dict[str, "JsonValue"]


class TurboStreamError(ValueError):
    """Raised when the embedded data is missing or malformed."""


def extract_payload(html: str) -> str:
    """Return the concatenated turbo-stream text enqueued by the page."""
    decoder = json.JSONDecoder()
    chunks: list[str] = []
    for match in _ENQUEUE_RE.finditer(html):
        try:
            value, _ = decoder.raw_decode(html, match.end())
        except json.JSONDecodeError as err:
            raise TurboStreamError("invalid enqueue argument") from err
        if isinstance(value, str):
            chunks.append(value)
    if not chunks:
        raise TurboStreamError("no embedded page data")
    return "".join(chunks)


def decode(flat: list[JsonValue]) -> JsonValue:
    """Decode a flat turbo-stream array into nested values."""
    memo: dict[int, JsonValue] = {}

    def value(index: int) -> JsonValue:
        if index < 0:
            return _SPECIAL.get(index)  # type: ignore[return-value]
        if index in memo:
            return memo[index]
        if index >= len(flat):
            raise TurboStreamError(f"reference {index} out of range")
        raw = flat[index]
        if isinstance(raw, dict):
            obj: dict[str, JsonValue] = {}
            memo[index] = obj
            for key, ref in raw.items():
                key_value = flat[int(key[1:])] if key.startswith("_") else key
                if not isinstance(ref, int):
                    raise TurboStreamError("object value is not a reference")
                obj[str(key_value)] = value(ref)
            return obj
        if isinstance(raw, list):
            if raw and isinstance(raw[0], str):
                # Typed value (Date, Promise, Map...). Keep the first payload item.
                typed: JsonValue = raw[1] if len(raw) > 1 else None
                memo[index] = typed
                return typed
            items: list[JsonValue] = []
            memo[index] = items
            items.extend(value(ref) if isinstance(ref, int) else None for ref in raw)
            return items
        memo[index] = raw
        return raw

    return value(0)


def decode_text(text: str) -> dict[str, JsonValue]:
    """Decode turbo-stream text (the first line holds the data)."""
    first_line = text.split("\n", 1)[0]
    try:
        flat = json.loads(first_line)
    except json.JSONDecodeError as err:
        raise TurboStreamError("invalid stream JSON") from err
    if not isinstance(flat, list) or not flat:
        raise TurboStreamError("stream is not a list")
    root = decode(flat)
    if not isinstance(root, dict):
        raise TurboStreamError("stream root is not an object")
    return root


def decode_page(html: str) -> dict[str, JsonValue]:
    """Return the decoded root object of a page's turbo-stream."""
    return decode_text(extract_payload(html))


def find_route(root: dict[str, JsonValue], required_key: str) -> dict[str, JsonValue]:
    """Return the loader result whose ``data`` has ``required_key``.

    Two layouts exist. In page HTML the routes sit under ``loaderData`` and
    each is the loader result. In a ``.data`` (single fetch) response the
    routes sit at the top level and each wraps the loader result in
    ``{"data": result}``.
    """
    loader = root.get("loaderData")
    routes = loader.values() if isinstance(loader, dict) else root.values()
    for route in routes:
        if not isinstance(route, dict):
            continue
        for candidate in (route, route.get("data")):
            if not isinstance(candidate, dict):
                continue
            data = candidate.get("data")
            if isinstance(data, dict) and isinstance(data.get(required_key), dict):
                return candidate
    raise TurboStreamError(f"no route with {required_key}")


def rendered_at_ms(route: dict[str, JsonValue]) -> int | None:
    """Return when the server loaded the data (ms since epoch), if present."""
    state = route.get("dehydratedState")
    if not isinstance(state, dict) or not isinstance(state.get("queries"), list):
        return None
    times = [
        query["dehydratedAt"]
        for query in state["queries"]
        if isinstance(query, dict) and isinstance(query.get("dehydratedAt"), int)
    ]
    return max(times) if times else None  # type: ignore[return-value]
