"""Main-content extraction and HTML->Markdown (RFC-0001 section 4.3).

All trafilatura parameters are fixed here and not user-configurable (section
11). `deduplicate` must stay False: it uses a process-wide cache, which would
make output depend on the order pages are processed in.
"""

from __future__ import annotations

import logging
import warnings
from functools import cache
from typing import Any

from bs4 import Tag

_TRAFILATURA_ARGS: dict[str, Any] = {
    "include_tables": True,
    "include_comments": False,
    "include_images": False,
    "include_links": False,
    "deduplicate": False,
    "favor_precision": False,
    "favor_recall": False,
    "with_metadata": False,
}

logging.getLogger("trafilatura").setLevel(logging.CRITICAL)


def _extract(html: str, output_format: str) -> str:
    if not html.strip():
        return ""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import trafilatura

        result = trafilatura.extract(html, output_format=output_format, **_TRAFILATURA_ARGS)
    return result or ""


def main_text(cleaned_html: str) -> str:
    return _extract(cleaned_html, "txt")


def main_markdown(cleaned_html: str) -> str:
    return _extract(cleaned_html, "markdown")


def _code_language(el) -> str | None:  # type: ignore[no-untyped-def]
    for node in (el, el.find("code")):
        if node is None:
            continue
        for cls in node.get("class") or []:
            for prefix in ("language-", "lang-"):
                if cls.startswith(prefix):
                    return str(cls[len(prefix) :])
    return None


@cache
def _converter():  # type: ignore[no-untyped-def]
    from markdownify import MarkdownConverter

    return MarkdownConverter(
        heading_style="ATX",
        bullets="-",
        code_language_callback=_code_language,
    )


def to_markdown(html: str | Tag) -> str:
    """HTML (string or an already-parsed element) to Markdown.

    Passing a parsed element avoids a second BeautifulSoup parse; markdownify
    does not modify the tree.
    """
    conv = _converter()
    if isinstance(html, Tag):
        return str(conv.convert_soup(html)).strip()
    return str(conv.convert(html)).strip()
