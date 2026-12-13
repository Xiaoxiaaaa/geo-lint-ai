from conftest import fixture_html, ids, lint

from geolint_ai.models import RuleStatus

CHALLENGE = (
    "<html><head><title>Just a moment...</title></head><body>"
    "<script src='/cdn-cgi/challenge-platform/h/b/orchestrate/chl_page/v1'></script>"
    "</body></html>"
)


def test_non_2xx_is_e003_and_skips_content_rules():
    report = lint(fixture_html("clean_article.html"), kind="http", status=404)
    assert ids(report) == ["E003"]
    assert report.rule_status["W002"] is RuleStatus.SKIPPED
    assert report.skip_reasons["W002"] == "fetch-blocked"


def test_cloudflare_challenge_403():
    report = lint(CHALLENGE, kind="http", status=403)
    (d,) = report.diagnostics
    assert d.rule_id == "E003" and d.evidence["challenge_vendor"] == "cloudflare"


def test_cloudflare_challenge_with_200():
    assert ids(lint(CHALLENGE, kind="http", status=200)) == ["E003"]


def test_normal_200_page_passes():
    report = lint(fixture_html("clean_article.html"), kind="http", status=200)
    assert report.rule_status["E003"] is RuleStatus.PASSED


def test_local_files_skip_http_rules():
    report = lint(fixture_html("clean_article.html"))
    assert report.skip_reasons["E003"] == "requires a URL target"
    assert report.skip_reasons["W000"] == "requires a URL target"


def test_truncated_body_warns():
    report = lint(fixture_html("clean_article.html"), kind="http", truncated=True)
    assert "W000" in ids(report)
