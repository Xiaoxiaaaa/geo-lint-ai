"""DOM parsing, cleaning (RFC-0001 section 4.2), visibility and selectors."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup, Comment, Tag

REMOVED_TAGS = (
    "script",
    "style",
    "svg",
    "noscript",
    "template",
    "iframe",
    "canvas",
    "object",
    "embed",
)

_WS = re.compile(r"\s+")
_HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)


def parse(html: str) -> BeautifulSoup:
    # html.parser (not lxml) because it records sourceline/sourcepos.
    return BeautifulSoup(html, "html.parser")


def collapse_ws(text: str) -> str:
    return _WS.sub(" ", text).strip()


def is_explicitly_hidden(tag: Tag) -> bool:
    if tag.has_attr("hidden"):
        return True
    if str(tag.get("aria-hidden", "")).strip().lower() == "true":
        return True
    style = tag.get("style")
    return bool(style and _HIDDEN_STYLE.search(str(style)))


def extract_jsonld(soup: BeautifulSoup) -> list[Any]:
    blocks: list[Any] = []
    for script in soup.find_all("script"):
        if str(script.get("type", "")).strip().lower() != "application/ld+json":
            continue
        raw = script.string or script.get_text() or ""
        try:
            blocks.append(json.loads(raw))
        except ValueError:
            blocks.append({"@invalid": True})
    return blocks


def jsonld_types(blocks: list[Any]) -> list[str]:
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            t = node.get("@type")
            if isinstance(t, str):
                found.add(t)
            elif isinstance(t, list):
                found.update(x for x in t if isinstance(x, str))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(blocks)
    return sorted(found)


_DATA_SCRIPT_TYPES = ("application/ld+json", "application/json", "importmap", "text/template")


@dataclass(frozen=True)
class RawFacts:
    """What the rules need from the raw DOM, recorded before cleaning removes it.

    Collecting these during cleaning means the page is parsed once (html.parser
    is the most expensive step on large pages).
    """

    jsonld: list[Any] = field(default_factory=list)
    script_count: int = 0  # executable scripts (data blocks excluded)
    inline_script_bytes: int = 0  # all inline <script> bodies, data blocks included
    noscript: list[str] = field(default_factory=list)


def raw_facts(soup: BeautifulSoup) -> RawFacts:
    count = 0
    inline = 0
    for s in soup.find_all("script"):
        if str(s.get("type", "")).strip().lower() not in _DATA_SCRIPT_TYPES:
            count += 1
        if not s.get("src"):
            inline += len((s.string or s.get_text() or "").encode("utf-8"))
    return RawFacts(
        jsonld=extract_jsonld(soup),
        script_count=count,
        inline_script_bytes=inline,
        noscript=[collapse_ws(n.get_text(" ")) for n in soup.find_all("noscript")],
    )


def clean(html: str) -> BeautifulSoup:
    """Return a new, cleaned DOM. Source line numbers are preserved."""
    return clean_with_facts(html)[0]


def clean_with_facts(html: str) -> tuple[BeautifulSoup, RawFacts]:
    """Parse once: record RawFacts, then clean the same tree in place."""
    soup = parse(html)
    facts = raw_facts(soup)
    for tag in soup.find_all(REMOVED_TAGS):
        tag.decompose()
    for tag in soup.find_all(is_explicitly_hidden):
        if not tag.decomposed:
            tag.decompose()
    for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comment.extract()
    return soup, facts


def body_of(soup: BeautifulSoup) -> Tag | BeautifulSoup:
    body = soup.body
    return body if body is not None else soup


def visible_text(node: Tag | BeautifulSoup) -> str:
    return collapse_ws(node.get_text(" "))


def selector_for(tag: Tag) -> str:
    """A stable, readable CSS selector: `main > table:nth-of-type(2)`.

    Stops at the nearest ancestor with an id. Classes are included for
    readability only on the target element.
    """
    parts: list[str] = []
    node: Tag | None = tag
    while node is not None and isinstance(node, Tag) and node.name not in ("[document]",):
        if node.name in ("html", "body"):
            break
        ident = node.get("id")
        if ident:
            parts.append(f"{node.name}#{ident}")
            break
        part = node.name
        if node is tag:
            classes: list[str] = list(node.get("class") or [])
            if classes:
                part += "".join(f".{c}" for c in classes[:2])
            role = node.get("role")
            if role:
                part += f"[role={role}]"
        parent = node.parent
        if isinstance(parent, Tag):
            same = [c for c in parent.find_all(node.name, recursive=False)]
            if len(same) > 1:
                part += f":nth-of-type({same.index(node) + 1})"
        parts.append(part)
        node = parent if isinstance(parent, Tag) else None
    return " > ".join(reversed(parts)) or tag.name


def line_of(tag: Tag) -> int | None:
    return getattr(tag, "sourceline", None)


def column_of(tag: Tag) -> int | None:
    pos = getattr(tag, "sourcepos", None)
    return pos + 1 if pos is not None else None
