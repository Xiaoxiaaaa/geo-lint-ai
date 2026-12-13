"""Shared helpers for fetchers: decoding and site-path mapping."""

from __future__ import annotations

import codecs
import re
from pathlib import Path, PurePosixPath

from geolint_ai.core.inputs import FetchResult, PreflightResult, TextResource

__all__ = ["FetchResult", "PreflightResult", "TextResource", "decode_html", "site_path_for_file"]

_BOMS = (
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)
_META_CHARSET = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?\s*([A-Za-z0-9_\-:.]+)""", re.I)


def _valid_codec(name: str | None) -> str | None:
    if not name:
        return None
    try:
        return codecs.lookup(name).name
    except LookupError:
        return None


def decode_html(data: bytes, header_charset: str | None = None) -> str:
    """BOM -> HTTP charset -> <meta charset> -> UTF-8 (with replacement)."""
    for bom, bom_enc in _BOMS:
        if data.startswith(bom):
            return data[len(bom) :].decode(bom_enc, errors="replace")
    enc = _valid_codec(header_charset)
    if enc is None:
        m = _META_CHARSET.search(data[:4096])
        enc = _valid_codec(m.group(1).decode("ascii", "ignore")) if m else None
    return data.decode(enc or "utf-8", errors="replace")


def site_path_for_file(path: Path, site_root: Path | None) -> str:
    """Map a built file to its URL path: dist/docs/index.html -> /docs/ (RFC 3.2.1)."""
    if site_root is None:
        return "/"
    try:
        rel = path.resolve().relative_to(site_root.resolve())
    except ValueError:
        return "/"
    posix = PurePosixPath(*rel.parts)
    if posix.name == "index.html":
        parent = str(posix.parent)
        return "/" if parent == "." else f"/{parent}/"
    return f"/{posix}"
