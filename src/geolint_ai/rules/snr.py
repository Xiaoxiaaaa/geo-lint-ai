"""W002 low-snr, I002 low-fact-density (RFC-0001 section 5.3)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from bs4 import Tag

from geolint_ai.core import dom
from geolint_ai.core.context import AnalysisContext
from geolint_ai.models import Diagnostic, Severity
from geolint_ai.rules.base import Rule, SkipRule, register
from geolint_ai.rules.patterns import count_fact_signals

_WS_ALL = re.compile(r"\s+")
_MIN_KEY = 20  # characters; shorter main-text lines are too ambiguous to match
_MAX_KEYS = 200
_MAX_DEPTH = 40


def snr(ctx: AnalysisContext) -> float:
    return ctx.tokens_main / max(1, ctx.tokens_all_visible)


def _main_keys(main_text: str) -> list[str]:
    """Whitespace-free main-text lines, used to recognise blocks that hold main content.

    Whitespace is removed on both sides because trafilatura and BeautifulSoup
    put spaces around inline tags differently (and CJK text has none).
    """
    keys = [_WS_ALL.sub("", ln) for ln in main_text.splitlines()]
    keys = [k for k in keys if len(k) >= _MIN_KEY and "|" not in k]
    if len(keys) > _MAX_KEYS:
        step = len(keys) / _MAX_KEYS
        keys = [keys[int(i * step)] for i in range(_MAX_KEYS)]
    return keys


def noise_sources(ctx: AnalysisContext, limit: int = 5) -> list[dict[str, Any]]:
    """The largest blocks that contain no main content, by token count.

    Walks down from <body>: a child that contains main-content text is entered,
    a child that does not is a noise block (reported whole). This finds
    boilerplate whatever its tag or class: nav, footers, cookie banners, but
    also e.g. tab panels that are hidden with CSS only (RFC 4.2 limitation).
    """
    keys = _main_keys(ctx.main_text)
    rows: list[dict[str, Any]] = []

    def visit(el: Tag, depth: int) -> None:
        for child in el.children:
            if not isinstance(child, Tag):
                continue
            text = dom.visible_text(child)
            if not text:
                continue
            flat = _WS_ALL.sub("", text)
            if keys and any(k in flat for k in keys):
                if depth < _MAX_DEPTH:
                    visit(child, depth + 1)
                continue
            rows.append(
                {
                    "selector": dom.selector_for(child),
                    "line": dom.line_of(child),
                    "tokens": ctx.token_count(text),
                }
            )

    body = dom.body_of(ctx.cleaned_soup)
    if isinstance(body, Tag):
        visit(body, 0)
    rows.sort(key=lambda r: (-r["tokens"], r["line"] or 0, r["selector"]))
    return rows[:limit]


@register
class LowSnr(Rule):
    id = "W002"
    name = "low-snr"
    default_severity = Severity.WARNING
    summary = "Main content is a small share of all visible text."
    explain = (
        "SNR = Tokens(main_text) / max(1, Tokens(all_visible_text)); triggers when "
        "SNR < min_snr (0.25). Skipped when the page has < 100 visible tokens. CSS-hidden "
        "elements cannot be detected statically and count as visible."
    )
    fix = (
        "Wrap the content in <main> / <article>; trim navigation, footers and "
        "recommendation blocks; inject cookie banners after interaction."
    )

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:
        if ctx.tokens_all_visible < 100:
            raise SkipRule("insufficient_content")
        value = snr(ctx)
        threshold = ctx.config.thresholds.min_snr
        if value >= threshold:
            return []
        return [
            self.diag(
                f"Signal-to-noise ratio {value:.2f} < {threshold:.2f} "
                f"({ctx.tokens_main} main / {ctx.tokens_all_visible} visible tokens)",
                metric=value,
                threshold=threshold,
                evidence={
                    "tokens_main": ctx.tokens_main,
                    "tokens_all_visible": ctx.tokens_all_visible,
                    "top_noise": noise_sources(ctx),
                },
            )
        ]


def fact_density(ctx: AnalysisContext) -> tuple[float, dict[str, int]]:
    cached = ctx.__dict__.get("_fact_density")
    if cached is None:
        counts = count_fact_signals(ctx.main_text)
        cached = (sum(counts.values()) / max(1, ctx.tokens_main) * 100, counts)
        ctx.__dict__["_fact_density"] = cached
    return cached


@register
class LowFactDensity(Rule):
    id = "I002"
    name = "low-fact-density"
    default_severity = Severity.INFO
    summary = "Few citable hard facts (numbers, prices, dates, percentages) per 100 tokens."
    explain = (
        "FactDensity = matches / Tokens(main_text) * 100; triggers when < min_fact_density "
        "(0.5) and the main text has >= 200 tokens. Narrative posts are naturally low, so "
        "this is informational only."
    )
    fix = "State concrete figures, dates and prices in text, not only in images or charts."

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:
        if ctx.tokens_main < 200:
            raise SkipRule("insufficient_content")
        value, counts = fact_density(ctx)
        threshold = ctx.config.thresholds.min_fact_density
        if value >= threshold:
            return []
        return [
            self.diag(
                f"Fact density {value:.2f} per 100 tokens < {threshold:.2f}",
                metric=value,
                threshold=threshold,
                evidence={"signals": counts, "tokens_main": ctx.tokens_main},
            )
        ]
