"""W002 low-snr, I002 low-fact-density (RFC-0001 section 5.3)."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from bs4 import Tag

from geolint_ai.core import dom
from geolint_ai.core.context import AnalysisContext
from geolint_ai.models import Diagnostic, Severity
from geolint_ai.rules.base import Rule, SkipRule, register
from geolint_ai.rules.patterns import count_fact_signals

NOISE_SELECTORS = (
    "nav",
    "header",
    "footer",
    "aside",
    "[role=navigation]",
    "[role=banner]",
    "[role=contentinfo]",
    "[role=complementary]",
    "[role=dialog]",
    "[class*=cookie]",
    "[id*=cookie]",
    "[class*=consent]",
    "[id*=consent]",
    "[class*=newsletter]",
    "[class*=related]",
    "[class*=breadcrumb]",
)


def snr(ctx: AnalysisContext) -> float:
    return ctx.tokens_main / max(1, ctx.tokens_all_visible)


def noise_sources(ctx: AnalysisContext, limit: int = 5) -> list[dict[str, Any]]:
    """Largest boilerplate blocks (outermost matches only), by token count."""
    body = dom.body_of(ctx.cleaned_soup)
    candidates: list[Tag] = []
    seen: set[int] = set()
    for selector in NOISE_SELECTORS:
        for el in body.select(selector):
            if id(el) not in seen and el.name not in ("main", "article", "body"):
                seen.add(id(el))
                candidates.append(el)
    candidate_ids = {id(el) for el in candidates}
    outer = [el for el in candidates if not any(id(p) in candidate_ids for p in el.parents)]
    rows: list[dict[str, Any]] = []
    for el in outer:
        tokens = ctx.token_count(dom.visible_text(el))
        if tokens:
            rows.append(
                {"selector": dom.selector_for(el), "line": dom.line_of(el), "tokens": tokens}
            )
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
