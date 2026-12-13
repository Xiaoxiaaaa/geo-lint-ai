"""Plain data handed from the fetchers to the core. No I/O here."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class FetchResult:
    target: str  # as given / displayed
    kind: str  # "http" | "file" | "stdin"
    html: str
    byte_count: int
    final_url: str | None = None
    status: int | None = None
    headers: dict[str, str] = field(default_factory=dict)
    content_type: str | None = None
    truncated: bool = False
    elapsed_ms: int | None = None
    site_path: str = "/"  # URL path used for robots.txt checks


@dataclass(frozen=True)
class TextResource:
    """A fetched /robots.txt or /llms.txt."""

    url: str
    status: int | None  # None = unreachable (timeout, DNS, TLS)
    text: str = ""
    error: str | None = None


@dataclass(frozen=True)
class PreflightResult:
    origin: str
    robots: TextResource
    llms: TextResource
