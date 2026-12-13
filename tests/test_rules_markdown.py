from conftest import fixture_html, ids, lint

from geolint_ai.models import RuleStatus


def _w003(report):
    return [d for d in report.diagnostics if d.rule_id == "W003"]


def test_div_grid_is_a_collapsed_table():
    report = lint(fixture_html("div_grid_table.html"))
    (d,) = _w003(report)
    assert d.evidence["reasons"] == ["aria-pseudo-table"]
    assert d.metric == 0.5
    assert d.location is not None and d.location.line == 18
    assert "pricing-matrix" in (d.location.selector or "")
    # role=presentation table is not counted
    assert report.metrics is not None
    assert (report.metrics.table_expected, report.metrics.table_retained) == (2, 1)


def test_nested_table_fails_with_reasons():
    report = lint(fixture_html("nested_table.html"))
    (d,) = _w003(report)
    assert "nested-table" in d.evidence["reasons"]
    assert "block-content-in-cell" in d.evidence["reasons"]
    assert report.metrics is not None and report.metrics.table_expected == 1


def test_good_table_passes():
    report = lint(fixture_html("clean_article.html"))
    assert report.rule_status["W003"] is RuleStatus.PASSED


def test_no_tables_skips():
    report = lint(fixture_html("heading_skip.html"))
    assert report.rule_status["W003"] is RuleStatus.SKIPPED


def test_layout_tables_are_excluded():
    html = (
        "<html><body><table><tr><td>only one row</td><td>x</td></tr></table>"
        "<table><tr><td>a</td></tr><tr><td>b</td></tr></table></body></html>"
    )
    assert lint(html).rule_status["W003"] is RuleStatus.SKIPPED


def test_retention_equal_to_threshold_passes():
    # 1 of 2 retained = 0.5; threshold 0.5 must pass, 0.51 must fail
    html = fixture_html("div_grid_table.html")
    assert not _w003(lint(html, overrides={"thresholds": {"min_table_retention": 0.5}}))
    assert _w003(lint(html, overrides={"thresholds": {"min_table_retention": 0.51}}))


def _checks(report):
    return [d.evidence["check"] for d in report.diagnostics if d.rule_id == "W004"]


def test_heading_problems_each_reported():
    report = lint(fixture_html("heading_skip.html"))
    assert _checks(report) == ["missing-h1", "level-skip", "empty-heading"]
    skip = next(d for d in report.diagnostics if d.evidence.get("check") == "level-skip")
    assert skip.location is not None and skip.location.line == 9
    assert skip.evidence["previous"]["text"] == "Plans"


def test_upward_skip_and_aria_headings_are_fine():
    html = (
        "<html><body><h1>T</h1><h2>a</h2><h3>b</h3><h4>c</h4><h2>d</h2>"
        "<div role='heading' aria-level='3'>e</div></body></html>"
    )
    assert "W004" not in ids(lint(html))


def test_aria_heading_level_skip_is_detected():
    html = "<html><body><h1>T</h1><div role='heading' aria-level='4'>deep</div></body></html>"
    assert _checks(lint(html)) == ["level-skip"]


def test_multiple_h1_is_opt_in():
    html = "<html><body><h1>A</h1><p>x</p><h1>B</h1></body></html>"
    assert "W004" not in ids(lint(html))
    report = lint(html, overrides={"rules": {"heading": {"allow_multiple_h1": False}}})
    assert _checks(report) == ["multiple-h1"]


def test_first_heading_not_h1_is_opt_in():
    html = "<html><body><h2>Nav</h2><h1>Title</h1></body></html>"
    assert "W004" not in ids(lint(html))
    report = lint(html, overrides={"rules": {"heading": {"first_heading_must_be_h1": True}}})
    assert _checks(report) == ["first-heading-not-h1"]


def test_hidden_headings_are_ignored():
    html = "<html><body><h1>T</h1><h4 hidden>x</h4><h4 style='display: none'>y</h4></body></html>"
    assert "W004" not in ids(lint(html))


def test_ragged_rows_are_column_mismatch():
    html = (
        "<html><body><table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2</td><td>3</td></tr>"
        "</table></body></html>"
    )
    (d,) = _w003(lint(html))
    assert d.evidence["reasons"] == ["column-mismatch"]


def test_colspan_table_that_converts_cleanly_is_retained():
    html = (
        "<html><body><table><tr><th>a</th><th>b</th></tr><tr><td colspan=2>wide</td></tr>"
        "<tr><td>1</td><td>2</td></tr></table></body></html>"
    )
    assert lint(html).rule_status["W003"] is RuleStatus.PASSED
