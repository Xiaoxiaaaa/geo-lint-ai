"""Fetch /robots.txt and /llms.txt once per origin."""

from __future__ import annotations

import httpx

from geolint_ai.config import HttpConfig
from geolint_ai.fetchers.base import PreflightResult, TextResource, decode_html
from geolint_ai.fetchers.http import read_limited

_MAX_TEXT = 512 * 1024  # Google stops reading robots.txt at 500 KiB


def fetch_text(url: str, client: httpx.Client) -> TextResource:
    try:
        with client.stream("GET", url) as resp:
            data, _ = read_limited(resp, _MAX_TEXT)
            return TextResource(
                url=url, status=resp.status_code, text=decode_html(data, resp.charset_encoding)
            )
    except httpx.HTTPError as exc:
        return TextResource(url=url, status=None, error=type(exc).__name__)


class PreflightCache:
    def __init__(self, client: httpx.Client, cfg: HttpConfig) -> None:
        self.client = client
        self.cfg = cfg
        self._cache: dict[str, PreflightResult] = {}

    def get(self, origin: str) -> PreflightResult:
        if origin not in self._cache:
            self._cache[origin] = PreflightResult(
                origin=origin,
                robots=fetch_text(f"{origin}/robots.txt", self.client),
                llms=fetch_text(f"{origin}/llms.txt", self.client),
            )
        return self._cache[origin]
