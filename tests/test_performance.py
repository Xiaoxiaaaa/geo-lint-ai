"""Regression guard for the RFC 14 budget. Bounds are loose: CI machines vary."""

import time

from conftest import fixture_html, make_ctx

from geolint_ai.core.engine import run


def test_single_page_analysis_is_fast(tokenizer):
    html = fixture_html("long_doc_with_code.html")
    make_ctx(html)  # warm imports and the tokenizer
    started = time.perf_counter()
    run(make_ctx(html))
    assert time.perf_counter() - started < 1.0
