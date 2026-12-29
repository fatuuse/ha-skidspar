"""HTTP client for skidspar.se."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Final
from urllib.parse import quote

import aiohttp

from .const import BASE_URL, LOGGER, REQUEST_TIMEOUT, RETRY_DELAYS_S, USER_AGENT
from .ratelimit import Throttle, parse_retry_after

FACILITY_ROUTE: Final = "routes/_layout_base.$county.$municipality._index.$facility"

_HEADERS: Final = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "sv-SE,sv;q=0.9",
}


class SkidsparError(Exception):
    """Base error for the client."""


class SkidsparConnectionError(SkidsparError):
    """The site could not be reached or answered with a server error."""


class SkidsparRateLimitedError(SkidsparConnectionError):
    """The site asked us to slow down (HTTP 429, or 503 with Retry-After)."""

    def __init__(self, retry_after: float) -> None:
        """Initialize with the pause in seconds."""
        super().__init__(f"rate limited, retry after {retry_after:.0f} s")
        self.retry_after = retry_after


class _TransientError(Exception):
    """A timeout or server error that is worth one more try."""


class SkidsparNotFoundError(SkidsparError):
    """The requested page does not exist (HTTP 404/410)."""


class SkidsparClient:
    """Fetch HTML pages from skidspar.se. Parsing is done elsewhere."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        base_url: str = BASE_URL,
        *,
        throttle: Throttle | None = None,
        retry_delays: Sequence[float] = RETRY_DELAYS_S,
    ) -> None:
        """Initialize the client.

        Share one ``throttle`` between all clients so requests stay apart and a
        rate-limit pause holds back every facility.
        """
        self._session = session
        self._base_url = base_url.rstrip("/")
        self._throttle = throttle or Throttle()
        self._retry_delays = tuple(retry_delays)

    def url(self, path: str) -> str:
        """Return an absolute URL for a site path."""
        return f"{self._base_url}{path}"

    async def _get(self, path: str) -> str:
        """GET a page; retry timeouts and server errors, respect rate limits."""
        paused = self._throttle.paused_for()
        if paused > 0:
            LOGGER.debug("GET %s skipped, rate-limit pause %.0f s left", path, paused)
            raise SkidsparRateLimitedError(paused)
        for attempt, delay in enumerate((*self._retry_delays, None)):
            try:
                return await self._get_once(path)
            except _TransientError as err:
                if delay is None:
                    raise SkidsparConnectionError(str(err)) from err
                LOGGER.debug("GET %s failed (%s), try %d in %.0f s", path, err, attempt + 2, delay)
                await asyncio.sleep(delay)
        raise AssertionError("unreachable")  # pragma: no cover

    async def _get_once(self, path: str) -> str:
        await self._throttle.wait_turn()
        # Another request may have hit a rate limit while this one waited its turn.
        paused = self._throttle.paused_for()
        if paused > 0:
            LOGGER.debug("GET %s skipped, rate-limit pause %.0f s left", path, paused)
            raise SkidsparRateLimitedError(paused)
        url = self.url(path)
        LOGGER.debug("GET %s", url)
        try:
            async with self._session.get(
                url,
                headers=_HEADERS,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
                allow_redirects=True,
            ) as response:
                status = response.status
                retry_after = response.headers.get("Retry-After")
                if status in (404, 410):
                    raise SkidsparNotFoundError(path)
                if status == 429 or (status == 503 and retry_after):
                    pause = parse_retry_after(retry_after)
                    self._throttle.pause(pause)
                    LOGGER.warning(
                        "skidspar.se answered HTTP %d, pausing all requests for %.0f s",
                        status,
                        pause,
                    )
                    raise SkidsparRateLimitedError(pause)
                if status >= 500:
                    raise _TransientError(f"HTTP {status} for {path}")
                if status >= 400:
                    raise SkidsparConnectionError(f"HTTP {status} for {path}")
                text = await response.text()
        except (TimeoutError, aiohttp.ClientError) as err:
            raise _TransientError(f"{type(err).__name__} for {path}") from err
        LOGGER.debug("GET %s -> %d characters", url, len(text))
        return text

    async def async_search(self, query: str) -> str:
        """Return the HTML of the search page for a query."""
        return await self._get(f"/sok?q={quote(query.strip())}")

    async def async_search_data(self, query: str) -> str:
        """Return the ``.data`` (turbo-stream) response of the search page."""
        return await self._get(f"/sok.data?q={quote(query.strip())}")

    async def async_get_facility(self, path: str) -> str:
        """Return the HTML of a facility overview page."""
        return await self._get(path)

    async def async_get_facility_data(self, path: str, *, facility_only: bool = True) -> str:
        """Return the ``.data`` (turbo-stream) response of a facility page.

        With ``facility_only`` the site leaves out menus, ads and the rest of the
        layout, which is a much smaller response.
        """
        query = f"?_routes={quote(FACILITY_ROUTE, safe='')}" if facility_only else ""
        return await self._get(f"{path}.data{query}")
