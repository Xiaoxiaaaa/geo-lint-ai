"""Plain HTTP fetching with httpx (RFC-0001 section 3.2.1). No JavaScript."""

from __future__ import annotations

import time
from urllib.parse import urlsplit

import httpx

from geolint_ai import __version__
from geolint_ai.config import HttpConfig
from geolint_ai.errors import FetchError
from geolint_ai.fetchers.base import FetchResult, decode_html

DEFAULT_UA = f"geo-lint/{__version__} (+https://github.com/Xiaoxiaaaa/geo-lint-ai)"

# Representative UA strings, for testing how YOUR OWN site (WAF, CDN) responds to
# AI crawlers. Do not use them to impersonate crawlers on sites you do not run.
UA_ALIASES = {
    "oai-searchbot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; "
    "OAI-SearchBot/1.0; +https://openai.com/searchbot",
    "chatgpt-user": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; "
    "ChatGPT-User/1.0; +https://openai.com/bot",
    "claude-searchbot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; "
    "Claude-SearchBot/1.0; +https://www.anthropic.com)",
    "claude-user": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; "
    "Claude-User/1.0; +https://www.anthropic.com)",
    "perplexitybot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; "
    "PerplexityBot/1.0; +https://perplexity.ai/perplexitybot)",
    "googlebot": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
    "bingbot": "Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)",
}


def resolve_user_agent(value: str | None) -> str:
    if not value:
        return DEFAULT_UA
    return UA_ALIASES.get(value.strip().lower(), value)


def make_client(cfg: HttpConfig) -> httpx.Client:
    return httpx.Client(
        follow_redirects=True,
        max_redirects=cfg.max_redirects,
        timeout=httpx.Timeout(cfg.timeout, connect=cfg.connect_timeout),
        headers={
            "User-Agent": resolve_user_agent(cfg.user_agent),
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        },
    )


def read_limited(resp: httpx.Response, limit: int) -> tuple[bytes, bool]:
    buf = bytearray()
    truncated = False
    for part in resp.iter_bytes():
        buf.extend(part)
        if len(buf) > limit:
            truncated = True
            del buf[limit:]
            break
    return bytes(buf), truncated


def _network_error(url: str, exc: Exception) -> FetchError:
    kind = {
        httpx.TimeoutException: "timed out",
        httpx.TooManyRedirects: "too many redirects",
        httpx.ConnectError: "connection failed",
    }
    for cls, label in kind.items():
        if isinstance(exc, cls):
            return FetchError(f"{url}: {label} ({exc})")
    return FetchError(f"{url}: {type(exc).__name__}: {exc}")


def fetch_url(url: str, client: httpx.Client, cfg: HttpConfig) -> FetchResult:
    started = time.perf_counter()
    try:
        with client.stream("GET", url) as resp:
            data, truncated = read_limited(resp, cfg.max_body_bytes)
            ctype = resp.headers.get("content-type")
            charset = resp.charset_encoding
            final = str(resp.url)
            status = resp.status_code
            headers = {k.lower(): v for k, v in resp.headers.items()}
    except httpx.HTTPError as exc:
        raise _network_error(url, exc) from None
    return FetchResult(
        target=url,
        kind="http",
        html=decode_html(data, charset),
        byte_count=len(data),
        final_url=final,
        status=status,
        headers=headers,
        content_type=ctype,
        truncated=truncated,
        elapsed_ms=int((time.perf_counter() - started) * 1000),
        site_path=_path_of(final),
    )


def _path_of(url: str) -> str:
    parts = urlsplit(url)
    path = parts.path or "/"
    return f"{path}?{parts.query}" if parts.query else path


def origin_of(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise FetchError(f"not an http(s) URL: {url}")
    return f"{parts.scheme}://{parts.netloc}"
