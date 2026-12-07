"""Tests for the request URLs of the client (no network)."""

from __future__ import annotations

import pytest

pytest.importorskip("aiohttp")

from custom_components.skidspar.api import (
    SkidsparClient,
    SkidsparConnectionError,
    SkidsparNotFoundError,
)


class _Recorder(SkidsparClient):
    def __init__(self) -> None:
        self.paths: list[str] = []

    async def _get(self, path: str) -> str:
        self.paths.append(path)
        return ""


async def test_facility_data_asks_for_the_facility_route_only() -> None:
    """The light request limits the response to the facility route."""
    client = _Recorder()
    await client.async_get_facility_data("/a/b/c")
    await client.async_get_facility_data("/a/b/c", facility_only=False)
    assert client.paths == [
        "/a/b/c.data?_routes=routes%2F_layout_base.%24county.%24municipality._index.%24facility",
        "/a/b/c.data",
    ]


class _FakeResponse:
    def __init__(self, status: int, text: str) -> None:
        self.status = status
        self._text = text

    async def __aenter__(self) -> _FakeResponse:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def text(self) -> str:
        return self._text


class _FakeSession:
    def __init__(self, status: int, text: str = "") -> None:
        self._response = _FakeResponse(status, text)

    def get(self, *args: object, **kwargs: object) -> _FakeResponse:
        return self._response


@pytest.mark.parametrize("status", [404, 410])
async def test_missing_facility_raises_not_found(status: int) -> None:
    """The site answers 404 (also on ``.data``) for an unknown facility."""
    body = '[{"_1":2},"error",["ErrorResponse",5,6,7],"Facility not found",404,""]'
    client = SkidsparClient(_FakeSession(status, body))  # type: ignore[arg-type]
    with pytest.raises(SkidsparNotFoundError):
        await client.async_get_facility_data("/uppsala/uppsala/test")


async def test_server_error_is_a_connection_error() -> None:
    """HTTP 5xx is not mistaken for a missing facility."""
    client = SkidsparClient(_FakeSession(503))  # type: ignore[arg-type]
    with pytest.raises(SkidsparConnectionError):
        await client.async_get_facility_data("/a/b/c")
