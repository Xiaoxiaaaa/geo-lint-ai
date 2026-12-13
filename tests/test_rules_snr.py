import pytest
from conftest import fixture_html, ids, lint, make_ctx

from geolint_ai.models import RuleStatus
from geolint_ai.rules.patterns import count_fact_signals
from geolint_ai.rules.snr import snr


def test_high_noise_triggers_w002_with_top_noise():
    report = lint(fixture_html("high_noise.html"))
    d = next(d for d in report.diagnostics if d.rule_id == "W002")
    assert d.metric is not None and d.metric < 0.25
    top = d.evidence["top_noise"]
    assert [t["selector"] for t in top][:2] == ["header", "footer"]
    assert top == sorted(top, key=lambda t: -t["tokens"])


def test_noise_blocks_are_found_by_content_not_by_tag():
    links = "".join(f"<li><a href='/p/{i}'>Popular package number {i}</a></li>" for i in range(80))
    article = " ".join(["Requests is an elegant and simple HTTP library for Python."] * 8)
    html = (
        f"<html><body><div class='x1'><ul>{links}</ul></div>"
        f"<main><h1>requests</h1><p>{article}</p></main></body></html>"
    )
    report = lint(html, overrides={"thresholds": {"min_snr": 0.99}})
    d = next(d for d in report.diagnostics if d.rule_id == "W002")
    top = d.evidence["top_noise"]
    assert top[0]["selector"] == "div.x1"  # no nav/footer tag or class needed
    assert all(t["selector"] != "main" for t in top)  # blocks with main text are entered


def test_clean_article_passes_and_snr_is_at_most_one():
    report = lint(fixture_html("clean_article.html"))
    assert "W002" not in ids(report)
    assert report.metrics is not None and report.metrics.snr is not None
    assert 0 < report.metrics.snr <= 1


def test_short_page_is_skipped():
    report = lint("<html><body><nav>a b c</nav><p>tiny</p></body></html>")
    assert report.rule_status["W002"] is RuleStatus.SKIPPED
    assert report.skip_reasons["W002"] == "insufficient_content"


def test_boundary_snr_equal_to_threshold_passes():
    html = fixture_html("high_noise.html")
    value = snr(make_ctx(html))
    assert "W002" not in ids(lint(html, overrides={"thresholds": {"min_snr": value}}))
    assert "W002" in ids(lint(html, overrides={"thresholds": {"min_snr": value + 1e-3}}))


def test_fact_density_info_for_narrative_text():
    text = " ".join(["We believe good writing is clear and kind to the reader."] * 40)
    report = lint(f"<html><body><main><h1>Essay</h1><p>{text}</p></main></body></html>")
    assert "I002" in ids(report)
    d = next(d for d in report.diagnostics if d.rule_id == "I002")
    assert d.severity.value == "info"


def test_fact_density_passes_for_numeric_page():
    assert "I002" not in ids(lint(fixture_html("ssr_nextjs.html")))


def test_fact_density_skipped_below_200_tokens():
    report = lint(fixture_html("heading_skip.html"))
    assert report.rule_status["I002"] is RuleStatus.SKIPPED


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("grew 35% last year", "percent"),
        ("grew 35.5 % last year", "percent"),
        ("增长百分之三十", "percent"),
        ("costs $29 a month", "currency"),
        ("costs €1,200", "currency"),
        ("only ¥99", "currency"),
        ("USD 10 per seat", "currency"),
        ("售价 99 元", "currency"),
        ("融资 3 万元", "currency"),
        ("on 2026-11-24", "date"),
        ("on Nov 24, 2026", "date"),
        ("于 2026年11月24日 发布", "date"),
        ("ships in Q3 2026", "date"),
        ("chunks of 512 tokens", "quantity"),
        ("a 10 MB limit", "quantity"),
        ("in 200ms", "quantity"),
        ("is 3x faster", "quantity"),
        ("快 5 倍", "quantity"),
        ("about 42 widgets", "number"),
    ],
)
def test_fact_patterns(text, category):
    counts = count_fact_signals(text)
    assert counts[category] == 1, counts
    assert sum(counts.values()) == 1, counts


def test_single_digits_are_not_facts():
    assert sum(count_fact_signals("step 1 of 3").values()) == 0
