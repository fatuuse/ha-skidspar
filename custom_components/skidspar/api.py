"""HTTP client for skidspar.se."""

from __future__ import annotations

from typing import Final
from urllib.parse import quote

import aiohttp

from .const import BASE_URL, LOGGER, REQUEST_TIMEOUT, USER_AGENT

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


class SkidsparNotFoundError(SkidsparError):
    """The requested page does not exist (HTTP 404/410)."""


class SkidsparClient:
    """Fetch HTML pages from skidspar.se. Parsing is done elsewhere."""

    def __init__(self, session: aiohttp.ClientSession, base_url: str = BASE_URL) -> None:
        """Initialize the client."""
        self._session = session
        self._base_url = base_url.rstrip("/")

    def url(self, path: str) -> str:
        """Return an absolute URL for a site path."""
        return f"{self._base_url}{path}"

    async def _get(self, path: str) -> str:
        url = self.url(path)
        LOGGER.debug("GET %s", url)
        try:
            async with self._session.get(
                url,
                headers=_HEADERS,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
                allow_redirects=True,
            ) as response:
                if response.status in (404, 410):
                    raise SkidsparNotFoundError(path)
                if response.status >= 400:
                    raise SkidsparConnectionError(f"HTTP {response.status} for {path}")
                text = await response.text()
        except (TimeoutError, aiohttp.ClientError) as err:
            raise SkidsparConnectionError(f"{type(err).__name__} for {path}") from err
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

    async def async_get_reports(self, path: str) -> str:
        """Return the HTML of a facility report page (used for debug dumps)."""
        return await self._get(f"{path}/rapporter")
