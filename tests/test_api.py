"""Tests for the HTTP client: URLs, status codes, retries and rate limits (no network)."""

from __future__ import annotations

import pytest

pytest.importorskip("aiohttp")

from custom_components.skidspar.api import (
    SkidsparClient,
    SkidsparConnectionError,
    SkidsparNotFoundError,
    SkidsparRateLimitedError,
)
from custom_components.skidspar.ratelimit import Throttle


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
    def __init__(self, status: int, text: str = "", headers: dict[str, str] | None = None) -> None:
        self.status = status
        self.headers = headers or {}
        self._text = text

    async def __aenter__(self) -> _FakeResponse:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def text(self) -> str:
        return self._text


class _FakeSession:
    """Answers with the given responses in order; the last one repeats."""

    def __init__(self, *responses: _FakeResponse) -> None:
        self._responses = list(responses)
        self.calls = 0

    def get(self, *args: object, **kwargs: object) -> _FakeResponse:
        self.calls += 1
        if len(self._responses) > 1:
            return self._responses.pop(0)
        return self._responses[0]


def _client(session: _FakeSession, retries: int = 0) -> SkidsparClient:
    """Return a client without pacing and with instant retries."""
    return SkidsparClient(
        session,  # type: ignore[arg-type]
        throttle=Throttle(min_interval=0),
        retry_delays=(0.0,) * retries,
    )


@pytest.mark.parametrize("status", [404, 410])
async def test_missing_facility_raises_not_found(status: int) -> None:
    """The site answers 404 (also on ``.data``) for an unknown facility."""
    body = '[{"_1":2},"error",["ErrorResponse",5,6,7],"Facility not found",404,""]'
    session = _FakeSession(_FakeResponse(status, body))
    with pytest.raises(SkidsparNotFoundError):
        await _client(session, retries=2).async_get_facility_data("/uppsala/uppsala/test")
    assert session.calls == 1


async def test_server_error_is_a_connection_error_after_retries() -> None:
    """HTTP 5xx is retried, then reported as a connection error (not a missing facility)."""
    session = _FakeSession(_FakeResponse(503))
    with pytest.raises(SkidsparConnectionError) as err:
        await _client(session, retries=2).async_get_facility_data("/a/b/c")
    assert not isinstance(err.value, SkidsparRateLimitedError)
    assert session.calls == 3


async def test_a_retry_can_succeed() -> None:
    """A server error followed by a good answer returns the page."""
    session = _FakeSession(_FakeResponse(500), _FakeResponse(200, "ok"))
    assert await _client(session, retries=1).async_get_facility_data("/a/b/c") == "ok"
    assert session.calls == 2


async def test_other_client_errors_are_not_retried() -> None:
    """HTTP 4xx other than 404/410/429 fails at once."""
    session = _FakeSession(_FakeResponse(403))
    with pytest.raises(SkidsparConnectionError):
        await _client(session, retries=2).async_get_facility_data("/a/b/c")
    assert session.calls == 1


@pytest.mark.parametrize(
    ("status", "headers", "pause"),
    [
        (429, {"Retry-After": "120"}, 120),
        (429, {}, 15 * 60),
        (503, {"Retry-After": "600"}, 600),
    ],
)
async def test_rate_limit_pauses_every_request(
    status: int, headers: dict[str, str], pause: float
) -> None:
    """429 (or 503 with Retry-After) is not retried and holds back later requests."""
    session = _FakeSession(_FakeResponse(status, headers=headers), _FakeResponse(200, "ok"))
    client = _client(session, retries=2)
    with pytest.raises(SkidsparRateLimitedError) as err:
        await client.async_get_facility_data("/a/b/c")
    assert err.value.retry_after == pause
    assert session.calls == 1

    with pytest.raises(SkidsparRateLimitedError):
        await client.async_get_facility_data("/a/b/c")
    assert session.calls == 1


async def test_clients_sharing_a_throttle_share_the_pause() -> None:
    """A pause from one facility's client also holds back another client."""
    throttle = Throttle(min_interval=0)
    limited = _FakeSession(_FakeResponse(429, headers={"Retry-After": "300"}))
    other = _FakeSession(_FakeResponse(200, "ok"))
    first = SkidsparClient(limited, throttle=throttle, retry_delays=())  # type: ignore[arg-type]
    second = SkidsparClient(other, throttle=throttle, retry_delays=())  # type: ignore[arg-type]
    with pytest.raises(SkidsparRateLimitedError):
        await first.async_get_facility_data("/a/b/c")
    with pytest.raises(SkidsparRateLimitedError):
        await second.async_get_facility_data("/d/e/f")
    assert other.calls == 0


async def test_a_request_waiting_its_turn_respects_a_new_pause() -> None:
    """A request queued behind a rate-limited one is not sent."""
    throttle = Throttle(min_interval=0)
    session = _FakeSession(_FakeResponse(200, "ok"))
    client = SkidsparClient(session, throttle=throttle, retry_delays=())  # type: ignore[arg-type]

    original = throttle.wait_turn

    async def wait_then_pause() -> None:
        await original()
        throttle.pause(300)

    throttle.wait_turn = wait_then_pause  # type: ignore[method-assign]
    with pytest.raises(SkidsparRateLimitedError):
        await client.async_get_facility_data("/a/b/c")
    assert session.calls == 0
