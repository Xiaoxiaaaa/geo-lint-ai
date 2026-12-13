"""W003 md-table-collapsed, W004 heading-hierarchy-skip (RFC-0001 section 5.4)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from bs4 import Tag

from geolint_ai.core import dom, extractor
from geolint_ai.core.context import AnalysisContext
from geolint_ai.models import Diagnostic, Location, Severity
from geolint_ai.rules.base import Rule, SkipRule, register
from geolint_ai.rules.patterns import MD_TABLE_DELIM

# --- tables -------------------------------------------------------------------

_BLOCK_IN_CELL = (
    "p",
    "ul",
    "ol",
    "div",
    "br",
    "table",
    "pre",
    "blockquote",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "dl",
)


def _own_rows(table: Tag) -> list[Tag]:
    return [tr for tr in table.find_all("tr") if tr.find_parent("table") is table]


def _cells(row: Tag) -> list[Tag]:
    return row.find_all(["td", "th"], recursive=False)


def _span(cell: Tag, attr: str) -> int:
    try:
        return max(1, int(str(cell.get(attr, "1")).strip() or "1"))
    except ValueError:
        return 1


def _row_width(row: Tag) -> int:
    return sum(_span(c, "colspan") for c in _cells(row))


@dataclass
class TableResult:
    element: Tag
    ok: bool
    reasons: list[str]
    columns: int


def _has_table_role(tag: Tag) -> bool:
    return str(tag.get("role", "")).strip().lower() in ("table", "grid")


def expected_tables(ctx: AnalysisContext) -> list[Tag]:
    body = dom.body_of(ctx.cleaned_soup)
    found: list[Tag] = []
    for table in body.find_all("table"):
        if table.find_parent("table") is not None:
            continue  # nested: only the outermost table counts
        if str(table.get("role", "")).lower() in ("presentation", "none"):
            continue
        rows = _own_rows(table)
        if len(rows) < 2 or _row_width(rows[0]) < 2:
            continue
        found.append(table)
    for el in body.find_all(_has_table_role):
        if el.name == "table":
            continue
        if el.find_parent(attrs={"role": ["table", "grid"]}) or el.find_parent("table"):
            continue
        found.append(el)
    found.sort(key=lambda t: (dom.line_of(t) or 0, dom.column_of(t) or 0))
    return found


_UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")


def _cell_count(line: str) -> int:
    inner = line.strip()
    inner = inner[1:] if inner.startswith("|") else inner
    inner = inner[:-1] if inner.endswith("|") and not inner.endswith("\\|") else inner
    return len(_UNESCAPED_PIPE.split(inner))


def _delimiter_columns(markdown: str) -> list[int]:
    return [
        _cell_count(line)
        for line in markdown.splitlines()
        if "-" in line and MD_TABLE_DELIM.match(line)
    ]


def _row_columns(markdown: str) -> list[int]:
    return [_cell_count(line) for line in markdown.splitlines() if line.lstrip().startswith("|")]


def _failure_reasons(el: Tag, markdown: str, expected_cols: int) -> list[str]:
    """Why a table failed to convert. Several reasons can apply at once."""
    reasons: list[str] = []
    if el.name != "table":
        return ["aria-pseudo-table"]
    if el.find("table") is not None:
        reasons.append("nested-table")
    cells = [c for r in _own_rows(el) for c in _cells(r)]
    if any(_span(c, "colspan") > 1 or _span(c, "rowspan") > 1 for c in cells):
        reasons.append("colspan-rowspan")
    rows = _own_rows(el)
    if rows and el.find("thead") is None and not rows[0].find("th", recursive=False):
        reasons.append("no-header-row")
    if any(c.find(_BLOCK_IN_CELL) is not None for c in cells):
        reasons.append("block-content-in-cell")
    source_ragged = len({_row_width(r) for r in rows}) > 1
    converted_wrong = any(n != expected_cols for n in _row_columns(markdown))
    explained = {"nested-table", "block-content-in-cell"} & set(reasons)
    if source_ragged or (converted_wrong and not explained):
        reasons.append("column-mismatch")
    return reasons or ["conversion-failed"]


def check_table(el: Tag) -> TableResult:
    if el.name == "table":
        rows = _own_rows(el)
        expected_cols = _row_width(rows[0]) if rows else 0
    else:
        expected_cols = 0
    markdown = extractor.to_markdown(el)
    delim = _delimiter_columns(markdown)
    # RFC 5.4.1 asks for a delimiter row whose width matches the source's first
    # row. We also require every converted row to have that width: markdownify
    # flattens nested tables into one row full of stray "|" cells, which keeps
    # the delimiter intact but destroys the row/column mapping.
    ok = (
        el.name == "table"
        and bool(delim)
        and delim[0] == expected_cols
        and all(n == expected_cols for n in _row_columns(markdown))
    )
    reasons = [] if ok else _failure_reasons(el, markdown, expected_cols)
    return TableResult(element=el, ok=ok, reasons=reasons, columns=expected_cols)


def table_results(ctx: AnalysisContext) -> list[TableResult]:
    cached = ctx.__dict__.get("_table_results")
    if cached is None:
        cached = [check_table(t) for t in expected_tables(ctx)]
        ctx.__dict__["_table_results"] = cached
    return cached


@register
class MdTableCollapsed(Rule):
    id = "W003"
    name = "md-table-collapsed"
    default_severity = Severity.WARNING
    summary = "Tables that do not survive HTML-to-Markdown conversion."
    explain = (
        "Expected tables: data <table>s (not role=presentation/none, >= 2 rows and >= 2 "
        "columns, outermost only) plus [role=table]/[role=grid] non-table elements. Each "
        "is converted with markdownify on its own and counts as retained if the output "
        "has a GFM delimiter row whose column count equals the source's first row. "
        "TableRetention = retained / expected; triggers when < min_table_retention (0.85). "
        "One diagnostic per failed table, with reasons."
    )
    fix = (
        "Use native <table> with <thead>/<th> for tabular data; avoid colspan/rowspan "
        "and block elements (lists, paragraphs) inside cells."
    )

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:
        results = table_results(ctx)
        if not results:
            raise SkipRule("no_tables")
        ok = sum(r.ok for r in results)
        retention = ok / len(results)
        threshold = ctx.config.thresholds.min_table_retention
        if retention >= threshold:
            return []
        failed = [r for r in results if not r.ok]
        out = []
        for r in failed:
            el = r.element
            out.append(
                self.diag(
                    f"Table retention {retention:.2f} < {threshold:.2f} "
                    f"({len(failed)} of {len(results)} tables lost in Markdown): "
                    f"{', '.join(r.reasons)}",
                    metric=retention,
                    threshold=threshold,
                    location=Location(
                        line=dom.line_of(el),
                        column=dom.column_of(el),
                        selector=dom.selector_for(el),
                    ),
                    evidence={"reasons": r.reasons, "expected": len(results), "retained": ok},
                )
            )
        return out


# --- headings -------------------------------------------------------------------

_H_LEVEL = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}


@dataclass
class Heading:
    level: int
    text: str
    element: Tag


def _heading_level(tag: Tag) -> int | None:
    """h1-h6 level; for role=heading, aria-level wins (ARIA default is 2)."""
    native = _H_LEVEL.get(tag.name)
    if str(tag.get("role", "")).lower() != "heading":
        return native
    try:
        return min(6, max(1, int(str(tag.get("aria-level", "")).strip())))
    except ValueError:
        return native if native is not None else 2


def headings(ctx: AnalysisContext) -> list[Heading]:
    body = dom.body_of(ctx.cleaned_soup)
    out = []
    for tag in body.find_all(
        lambda t: t.name in _H_LEVEL or str(t.get("role", "")).lower() == "heading"
    ):
        level = _heading_level(tag)
        if level is not None:
            out.append(Heading(level, dom.visible_text(tag), tag))
    return out


def _ref(h: Heading) -> dict[str, Any]:
    return {"level": h.level, "text": h.text[:120], "line": dom.line_of(h.element)}


def _loc(h: Heading) -> Location:
    return Location(
        line=dom.line_of(h.element),
        column=dom.column_of(h.element),
        selector=dom.selector_for(h.element),
    )


@register
class HeadingHierarchySkip(Rule):
    id = "W004"
    name = "heading-hierarchy-skip"
    default_severity = Severity.WARNING
    summary = "Broken heading outline: no H1, skipped levels or empty headings."
    explain = (
        "Looks at visible h1-h6 and [role=heading][aria-level]. Sub-checks: missing-h1, "
        "level-skip (a step down of more than one level, e.g. H2 -> H4; stepping up is "
        "fine), empty-heading. Optional: multiple-h1 ([rules.heading] allow_multiple_h1 = "
        "false) and first-heading-not-h1 (first_heading_must_be_h1 = true). One "
        "diagnostic per problem."
    )
    fix = "Choose heading levels for document structure, and size them with CSS."

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:
        if ctx.tokens_all_visible == 0:
            raise SkipRule("no_visible_content")  # an empty shell is W001's job
        cfg = ctx.config.rules.heading
        hs = headings(ctx)
        out: list[Diagnostic] = []
        h1s = [h for h in hs if h.level == 1]
        if not h1s:
            out.append(
                self.diag(
                    "Page has no H1",
                    evidence={"check": "missing-h1", "first_heading": _ref(hs[0]) if hs else None},
                )
            )
        if cfg.first_heading_must_be_h1 and hs and hs[0].level != 1:
            out.append(
                self.diag(
                    f"First heading is H{hs[0].level}, not H1",
                    location=_loc(hs[0]),
                    evidence={"check": "first-heading-not-h1", "heading": _ref(hs[0])},
                )
            )
        if not cfg.allow_multiple_h1 and len(h1s) > 1:
            for h in h1s[1:]:
                out.append(
                    self.diag(
                        f'Additional H1 "{h.text[:60]}" (first H1 is "{h1s[0].text[:60]}")',
                        location=_loc(h),
                        evidence={
                            "check": "multiple-h1",
                            "heading": _ref(h),
                            "first": _ref(h1s[0]),
                        },
                    )
                )
        prev: Heading | None = None
        for h in hs:
            if not h.text:
                out.append(
                    self.diag(
                        f"Empty H{h.level} heading",
                        location=_loc(h),
                        evidence={"check": "empty-heading", "heading": _ref(h)},
                    )
                )
            if prev is not None and h.level > prev.level + 1:
                out.append(
                    self.diag(
                        f'Heading level skips H{prev.level} -> H{h.level}: "{h.text[:60]}"',
                        metric=float(h.level - prev.level),
                        threshold=1.0,
                        location=_loc(h),
                        evidence={
                            "check": "level-skip",
                            "heading": _ref(h),
                            "previous": _ref(prev),
                        },
                    )
                )
            prev = h
        return out
