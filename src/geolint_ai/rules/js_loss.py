"""W001 suspected-csr-shell; E001 / W007 (need --render, arrive in v0.2)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from geolint_ai.core import dom
from geolint_ai.core.context import AnalysisContext
from geolint_ai.models import Diagnostic, Location, Severity
from geolint_ai.rules.base import Capability, Rule, register

MOUNT_SELECTORS = (
    "#root",
    "#app",
    "#__next",
    "#__nuxt",
    "#___gatsby",
    "#svelte",
    "app-root",
    "[data-reactroot]",
    "[ng-version]",
)
_NOSCRIPT_JS = re.compile(
    r"enable\s+JavaScript|JavaScript\s+(?:is\s+)?(?:required|disabled|must be enabled)"
    r"|(?:启用|开启|打开|需要|允许)\s*JavaScript",
    re.I,
)


def inline_script_ratio(ctx: AnalysisContext) -> float:
    total = len(ctx.raw_html.encode("utf-8"))
    if total == 0:
        return 0.0
    script_bytes = sum(
        len((s.string or s.get_text() or "").encode("utf-8"))
        for s in ctx.soup.find_all("script")
        if not s.get("src")
    )
    return script_bytes / total


def empty_mount_points(ctx: AnalysisContext) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    seen: set[int] = set()
    for selector in MOUNT_SELECTORS:
        for el in ctx.cleaned_soup.select(selector):
            if id(el) in seen:
                continue
            seen.add(id(el))
            if not dom.visible_text(el):
                found.append(
                    {"selector": selector, "element": dom.selector_for(el), "line": dom.line_of(el)}
                )
    return found


@register
class SuspectedCsrShell(Rule):
    id = "W001"
    name = "suspected-csr-shell"
    default_severity = Severity.WARNING
    summary = "The HTML looks like a client-side-rendering shell with no readable content."
    explain = (
        "Triggers when Tokens(main_text) < csr_min_tokens (50) AND either an SPA mount "
        "point (#root, #app, #__next, #__nuxt, #___gatsby, #svelte, app-root, "
        "[data-reactroot], [ng-version]) is empty after cleaning, or inline <script> "
        "bytes exceed csr_script_ratio (0.7) of the HTML. SSR pages that keep content "
        "inside #__next do not trigger."
    )
    fix = (
        "Render the core content and JSON-LD on the server: SSR, SSG or prerendering "
        "(Next.js, Nuxt, Astro, prerender.io)."
    )

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:
        th = ctx.config.thresholds
        tokens = ctx.tokens_main
        if tokens >= th.csr_min_tokens:
            return []
        mounts = empty_mount_points(ctx)
        ratio = inline_script_ratio(ctx)
        if not mounts and ratio <= th.csr_script_ratio:
            return []
        evidence: dict[str, object] = {
            "tokens_main": tokens,
            "empty_mount_points": mounts,
            "inline_script_ratio": round(ratio, 4),
        }
        noscript = [
            dom.collapse_ws(n.get_text(" "))[:200]
            for n in ctx.soup.find_all("noscript")
            if _NOSCRIPT_JS.search(n.get_text(" "))
        ]
        if noscript:
            evidence["noscript"] = noscript
        reason = (
            f"empty mount point {mounts[0]['selector']}"
            if mounts
            else f"inline scripts are {ratio:.0%} of the HTML"
        )
        loc = None
        if mounts:
            line = mounts[0]["line"]
            loc = Location(
                line=line if isinstance(line, int) else None,
                selector=str(mounts[0]["element"]),
            )
        return [
            self.diag(
                f"Main content is only {tokens} tokens (< {th.csr_min_tokens}) and {reason}; "
                "crawlers that do not run JavaScript see an empty page",
                metric=float(tokens),
                threshold=float(th.csr_min_tokens),
                location=loc,
                evidence=evidence,
            )
        ]


class _RenderOnly(Rule):
    needs = frozenset({Capability.RENDER})
    since = "0.2"

    @property
    def implemented(self) -> bool:
        return False

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:  # pragma: no cover
        return []


@register
class JsRenderingLoss(_RenderOnly):
    id = "E001"
    name = "js-rendering-loss"
    default_severity = Severity.ERROR
    summary = "Too much content only appears after JavaScript runs."
    explain = (
        "LossRate = max(0, 1 - Tokens(T_raw) / max(1, Tokens(T_rendered))); triggers when "
        "LossRate > max_js_loss_rate (0.30). Replaces W001 when --render is on."
    )
    fix = SuspectedCsrShell.fix


@register
class JsonLdRequiresJs(_RenderOnly):
    id = "W007"
    name = "jsonld-requires-js"
    default_severity = Severity.WARNING
    summary = "JSON-LD types that only exist after rendering."
    explain = "@type values present in rendered JSON-LD but absent from the raw HTML."
    fix = "Emit JSON-LD on the server instead of injecting it via GTM or client scripts."
