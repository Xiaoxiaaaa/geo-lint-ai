from conftest import fixture_html, ids, lint, make_ctx

from geolint_ai.models import RuleStatus
from geolint_ai.rules.js_loss import inline_script_ratio


def test_csr_shell_triggers_w001_with_noscript_evidence():
    report = lint(fixture_html("csr_shell_react.html"))
    w001 = [d for d in report.diagnostics if d.rule_id == "W001"]
    assert len(w001) == 1
    d = w001[0]
    assert d.evidence["empty_mount_points"][0]["selector"] == "#root"
    assert "enable JavaScript" in d.evidence["noscript"][0]
    assert d.location is not None and d.location.line == 11


def test_shell_without_known_mount_point_triggers_w001():
    report = lint(fixture_html("csr_shell_sveltekit.html"))
    d = next(d for d in report.diagnostics if d.rule_id == "W001")
    assert "loads 1 script" in d.message
    assert d.evidence["tokens_all_visible"] == 0
    # an empty page should not also be told it lacks an H1
    assert report.rule_status["W004"] is RuleStatus.SKIPPED
    assert report.skip_reasons["W004"] == "no_visible_content"


def test_short_static_page_without_scripts_is_not_a_shell():
    assert "W001" not in ids(lint("<html><body><h1>Hi</h1><p>Short note.</p></body></html>"))


def test_jsonld_only_scripts_do_not_count():
    html = (
        "<html><body><h1>Hi</h1><p>Short.</p>"
        '<script type="application/ld+json">{"@type":"Thing"}</script></body></html>'
    )
    assert "W001" not in ids(lint(html))


def test_ssr_nextjs_with_content_does_not_trigger():
    report = lint(fixture_html("ssr_nextjs.html"))
    assert "W001" not in ids(report)
    assert report.rule_status["W001"] is RuleStatus.PASSED
    assert report.metrics is not None
    assert report.metrics.jsonld_types_raw == ["Article"]


def test_script_ratio_alone_triggers():
    blob = "var a=" + "1" * 5000 + ";"
    html = f"<html><body><p>Loading</p><script>{blob}</script></body></html>"
    ctx = make_ctx(html)
    assert inline_script_ratio(ctx) > 0.7
    assert "W001" in ids(lint(html))


def test_boundary_tokens_equal_to_threshold_does_not_trigger(tokenizer):
    # Find a main text of exactly N tokens, set csr_min_tokens = N.
    html = "<html><body><div id='app'></div><main><p>" + "word " * 60 + "</p></main></body></html>"
    ctx = make_ctx(html)
    n = ctx.tokens_main
    assert n > 0
    report = lint(html, overrides={"thresholds": {"csr_min_tokens": n}})
    assert "W001" not in ids(report)
    report = lint(html, overrides={"thresholds": {"csr_min_tokens": n + 1}})
    assert "W001" in ids(report)


def test_render_rules_are_skipped_without_render():
    report = lint(fixture_html("clean_article.html"))
    assert report.rule_status["E001"] is RuleStatus.SKIPPED
    assert report.skip_reasons["E001"] == "requires --render"
    assert report.rule_status["W007"] is RuleStatus.SKIPPED
