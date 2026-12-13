import pytest
from conftest import fixture_html, ids, lint

from geolint_ai.core.chunker import Chunk
from geolint_ai.models import RuleStatus
from geolint_ai.rules.patterns import pronoun_regex
from geolint_ai.rules.rag_chunks import _code_split, _orphan, _table_split


def _c(text: str, index: int = 1) -> Chunk:
    return Chunk(index=index, token_start=0, token_end=1, text=text)


def test_long_doc_reports_split_code_and_table():
    report = lint(fixture_html("long_doc_with_code.html"))
    d = next(d for d in report.diagnostics if d.rule_id == "W005")
    reasons = {r for c in d.evidence["chunks"] for r in c["reasons"]}
    assert reasons == {"split:code", "split:table"}
    assert "W008" in ids(report)
    assert report.metrics is not None and report.metrics.chunk_count > 2


def test_zh_orphans_trigger_w006():
    report = lint(fixture_html("zh_orphans.html"))
    d = next(d for d in report.diagnostics if d.rule_id == "W006")
    assert d.metric is not None and d.metric > 0.2
    assert all(c["reasons"][0].startswith("orphan:") for c in d.evidence["chunks"])


def test_short_page_skips_chunk_rules():
    report = lint(fixture_html("clean_article.html"))
    for rid in ("W005", "W006", "W008"):
        assert report.rule_status[rid] is RuleStatus.SKIPPED
        assert report.skip_reasons[rid] == "fewer_than_2_chunks"


def test_long_context_profile_reduces_chunking_problems():
    small = lint(fixture_html("long_doc_with_code.html"))
    big = lint(fixture_html("long_doc_with_code.html"), profile="long-context")
    assert small.metrics and big.metrics
    assert big.metrics.chunk_count < small.metrics.chunk_count


def test_code_split_counts_fences():
    assert _code_split(_c("```python\ncode\n"))
    assert not _code_split(_c("```\ncode\n```\n"))
    assert _code_split(_c("text\n~~~\n"))


def test_table_split_only_for_continuation_chunks():
    rows = "| a | 1 |\n| b | 2 |\n"
    assert _table_split(_c(rows))
    assert _table_split(_c("3 |\n" + rows))  # partial first row
    assert not _table_split(_c(rows, index=0))
    assert not _table_split(_c("| h | v |\n|---|---|\n" + rows))
    # a headerless table in the middle of a chunk is a conversion issue, not a split
    assert not _table_split(_c("tail of a sentence.\n\nSome intro:\n" + rows))


@pytest.mark.parametrize(
    ("text", "index", "expected"),
    [
        ("It is fast. More text.", 0, "It"),
        ("partial words. This plan includes seats.", 1, "This"),
        ("partial words. Items are listed below.", 1, None),  # whole word only
        ("partial words. Thats wrong.", 1, None),
        ("## Heading\nIt is here.", 0, None),  # chunk with a heading is never orphan
        ("no sentence boundary at all", 1, None),
        ("As mentioned before, this works.", 0, "As mentioned"),
        ("句子。它支持多租户。", 1, "它"),
        ("句子。此外，还支持导出。", 1, None),
        ("句子。其他功能见下文。", 1, None),
        ("句子。该公司成立于2010年。", 1, None),
        ("句子。这款产品很好。", 1, None),
    ],
)
def test_orphan_detection(text, index, expected):
    assert _orphan(_c(text, index), pronoun_regex()) == expected


def test_extra_pronouns_from_config():
    assert _orphan(_c("Hierbei gilt.", 0), pronoun_regex(["Hierbei"])) == "Hierbei"
    assert _orphan(_c("Hierbei gilt.", 0), pronoun_regex()) is None
