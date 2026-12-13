"""AnalysisContext: immutable inputs plus lazily derived artefacts (RFC 3.3 / 6.4)."""

from __future__ import annotations

import re
from functools import cached_property
from typing import Any

from bs4 import BeautifulSoup

from geolint_ai.config import ResolvedConfig
from geolint_ai.core import dom, extractor
from geolint_ai.core.chunker import Chunk, chunk
from geolint_ai.core.inputs import FetchResult, PreflightResult
from geolint_ai.core.tokens import Tokenizer

_TABLE_DELIM_ROW = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")


class AnalysisContext:
    def __init__(
        self,
        fetch: FetchResult,
        config: ResolvedConfig,
        tokenizer: Tokenizer,
        preflight: PreflightResult | None = None,
        rendered_html: str | None = None,
    ) -> None:
        self.fetch = fetch
        self.config = config
        self.tokenizer = tokenizer
        self.preflight = preflight
        self.rendered_html = rendered_html

    # --- raw ---------------------------------------------------------------

    @property
    def raw_html(self) -> str:
        return self.fetch.html

    @cached_property
    def soup(self) -> BeautifulSoup:
        """The raw DOM (scripts, noscript etc. still present). Parsed on demand only;
        rules should prefer `raw_facts`, which comes free with the cleaned DOM."""
        return dom.parse(self.raw_html)

    @cached_property
    def _cleaned(self) -> tuple[BeautifulSoup, dom.RawFacts]:
        return dom.clean_with_facts(self.raw_html)

    @property
    def raw_facts(self) -> dom.RawFacts:
        return self._cleaned[1]

    @property
    def jsonld_blocks(self) -> list[Any]:
        return self.raw_facts.jsonld

    # --- cleaned -----------------------------------------------------------

    @property
    def cleaned_soup(self) -> BeautifulSoup:
        return self._cleaned[0]

    @cached_property
    def cleaned_html(self) -> str:
        return str(self.cleaned_soup)

    @cached_property
    def all_visible_text(self) -> str:
        return dom.visible_text(dom.body_of(self.cleaned_soup))

    @cached_property
    def main_text(self) -> str:
        return extractor.main_text(self.cleaned_html)

    @cached_property
    def main_markdown(self) -> str:
        return extractor.main_markdown(self.cleaned_html)

    @cached_property
    def page_markdown(self) -> str:
        return extractor.to_markdown(dom.body_of(self.cleaned_soup))

    # --- tokens ------------------------------------------------------------

    def token_count(self, text: str) -> int:
        return self.tokenizer.count(text)

    @cached_property
    def main_text_plain(self) -> str:
        """main_text without table markup, whitespace collapsed.

        trafilatura's txt output renders tables as "| a | b |" plus a "|---|"
        row and keeps line breaks; all_visible_text has neither. Counting the
        raw output would let SNR exceed 1, so both sides are counted as plain
        text.
        """
        lines = [ln for ln in self.main_text.splitlines() if not _TABLE_DELIM_ROW.match(ln)]
        return dom.collapse_ws(" ".join(lines).replace("|", " "))

    @cached_property
    def tokens_main(self) -> int:
        return self.token_count(self.main_text_plain)

    @cached_property
    def tokens_all_visible(self) -> int:
        return self.token_count(self.all_visible_text)

    # --- chunking ----------------------------------------------------------

    @cached_property
    def chunk_source(self) -> tuple[str, str | None]:
        """("main" | "body", reason-for-fallback-or-None). See RFC 4.3 / D3."""
        cfg = self.config.chunking
        if cfg.source == "body":
            return "body", None
        ratio = cfg.main_fallback_ratio
        visible = self.tokens_all_visible
        if ratio > 0 and visible >= 200 and self.tokens_main / max(1, visible) < ratio:
            share = self.tokens_main / max(1, visible)
            return "body", (
                f"main content is {share:.0%} of visible text (< {ratio:.0%}); "
                "chunking the whole body instead"
            )
        return "main", None

    @cached_property
    def chunk_markdown(self) -> str:
        source, _ = self.chunk_source
        return self.page_markdown if source == "body" else self.main_markdown

    @cached_property
    def chunks(self) -> list[Chunk]:
        cfg = self.config.chunking
        return chunk(self.chunk_markdown, self.tokenizer, cfg.size, cfg.overlap, cfg.strategy)
