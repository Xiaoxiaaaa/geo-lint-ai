"""E003 fetch-blocked, W000 input-truncated (RFC-0001 sections 3.2.1, 5.6)."""

from __future__ import annotations

import re
from collections.abc import Iterable

from geolint_ai.core.context import AnalysisContext
from geolint_ai.models import Diagnostic, Severity
from geolint_ai.rules.base import Capability, Rule, register

# (vendor, pattern) matched against the first 64 KiB of the body.
CHALLENGE_MARKERS: list[tuple[str, re.Pattern[str]]] = [
    ("cloudflare", re.compile(r"cf-chl|challenge-platform|cf_chl_opt|__cf_chl", re.I)),
    ("cloudflare", re.compile(r"<title>\s*Just a moment\.\.\.\s*</title>", re.I)),
    ("cloudflare", re.compile(r"Attention Required! \| Cloudflare", re.I)),
    ("akamai", re.compile(r"Access Denied.{0,400}Reference\s*#\s*[\d.a-f]+", re.I | re.S)),
    ("akamai", re.compile(r"_abck|bm-verify|akamai-bot", re.I)),
    ("imperva", re.compile(r"_Incapsula_Resource|Incapsula incident ID", re.I)),
    ("datadome", re.compile(r"captcha-delivery\.com|datadome", re.I)),
    ("perimeterx", re.compile(r"px-captcha|_pxCaptcha|perimeterx", re.I)),
]


def detect_challenge(html: str) -> str | None:
    head = html[:65536]
    for vendor, pattern in CHALLENGE_MARKERS:
        if pattern.search(head):
            return vendor
    return None


def fetch_blocked(ctx: AnalysisContext) -> tuple[bool, str | None]:
    """True when content rules must be skipped. Returns (blocked, vendor)."""
    if ctx.fetch.kind != "http":
        return False, None
    status = ctx.fetch.status or 0
    vendor = detect_challenge(ctx.raw_html)
    if not 200 <= status < 300:
        return True, vendor
    # A 2xx challenge page needs a strong marker; plain "datadome" mentions are
    # too common on normal pages, so only Cloudflare's explicit pages count.
    if vendor == "cloudflare" and re.search(
        r"cf-chl|challenge-platform|Just a moment", ctx.raw_html[:65536]
    ):
        return True, vendor
    return False, None


@register
class FetchBlocked(Rule):
    id = "E003"
    name = "fetch-blocked"
    default_severity = Severity.ERROR
    needs = frozenset({Capability.HTTP})
    content = False
    summary = "The page fetch returned a non-2xx status or a WAF / bot-challenge page."
    explain = (
        "Triggers on any non-2xx final status, or a 2xx response that is a Cloudflare "
        "challenge page. When it triggers, every content rule is skipped: linting an "
        "error or challenge page only produces misleading findings. Network failures "
        "(DNS, timeout, TLS) are runtime errors (exit code 2), not E003."
    )
    fix = (
        "Allow verified AI search crawlers in your WAF / bot protection (by their "
        "published IP ranges or signatures). In CI, lint the local build output instead."
    )

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:
        blocked, vendor = fetch_blocked(ctx)
        if not blocked:
            return []
        status = ctx.fetch.status
        what = f"a {vendor} challenge page" if vendor else f"HTTP {status}"
        return [
            self.diag(
                f"Fetch returned {what}; content rules were skipped",
                metric=float(status) if status is not None else None,
                evidence={"status": status, "challenge_vendor": vendor},
            )
        ]


@register
class InputTruncated(Rule):
    id = "W000"
    name = "input-truncated"
    default_severity = Severity.WARNING
    needs = frozenset({Capability.HTTP})
    content = False
    summary = "The response body exceeded max_body_bytes and was truncated."
    explain = "Bodies larger than [http] max_body_bytes (default 10 MiB) are cut before analysis."
    fix = "Pages this large are also likely to be truncated by AI crawlers; split the page."

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:
        if not ctx.fetch.truncated:
            return []
        limit = ctx.config.http.max_body_bytes
        return [
            self.diag(
                f"Response body was truncated at {limit} bytes; results are partial",
                metric=float(ctx.fetch.byte_count),
                threshold=float(limit),
            )
        ]
