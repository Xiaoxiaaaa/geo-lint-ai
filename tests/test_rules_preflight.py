from conftest import FIXTURES, fixture_html, ids, lint

from geolint_ai.core.inputs import TextResource
from geolint_ai.models import RuleStatus
from geolint_ai.rules.preflight import llms_txt_problem, locate_rule

PAGE = fixture_html("clean_article.html")


def robots(name: str) -> str:
    return (FIXTURES / "robots" / name).read_text()


def llms(name: str) -> str:
    return (FIXTURES / "llms" / name).read_text()


def _lint(robots_txt=(200, ""), llms_txt=(200, ""), path="/", **kw):
    return lint(PAGE, kind="http", site_path=path, robots=robots_txt, llms=llms_txt, **kw)


def test_preflight_skipped_without_site():
    report = lint(PAGE)
    for rid in ("E002", "I001", "I003"):
        assert report.rule_status[rid] is RuleStatus.SKIPPED
        assert report.skip_reasons[rid] == "requires a URL target or --site-url"


def test_allow_all():
    report = _lint((200, robots("allow_all.txt")), (200, llms("valid.txt")))
    assert not {"E002", "I001", "I003"} & set(ids(report))


def test_block_all_reports_every_search_bot_and_engine():
    report = _lint((200, robots("block_all.txt")), (200, llms("valid.txt")))
    e002 = [d for d in report.diagnostics if d.rule_id == "E002"]
    bots = [d.evidence["bot"] for d in e002]
    assert bots[:6] == [
        "OAI-SearchBot",
        "ChatGPT-User",
        "Claude-SearchBot",
        "Claude-User",
        "PerplexityBot",
        "Perplexity-User",
    ]
    assert "Googlebot" in bots and "Bingbot" in bots
    google = next(d for d in e002 if d.evidence["bot"] == "Googlebot")
    assert "AI Overviews" in google.message
    assert google.evidence["line"] == 3 and google.evidence["rule"] == "Disallow: /"
    assert "I003" in ids(report)


def test_search_engines_group_can_be_disabled():
    report = _lint(
        (200, robots("block_all.txt")),
        overrides={"preflight": {"search_engines": []}},
    )
    assert all(d.evidence.get("group") != "search_engines" for d in report.diagnostics)


def test_training_only_block_is_info():
    report = _lint((200, robots("block_training_only.txt")), (200, llms("valid.txt")))
    assert "E002" not in ids(report)
    i003 = next(d for d in report.diagnostics if d.rule_id == "I003")
    assert [b["bot"] for b in i003.evidence["bots"]] == ["GPTBot", "Google-Extended", "CCBot"]
    assert i003.severity.value == "info"


def test_path_specific_block_uses_target_path():
    r = (200, robots("block_docs_for_oai.txt"))
    assert "E002" not in ids(_lint(r, path="/pricing"))
    assert "E002" not in ids(_lint(r, path="/docs/public/intro"))
    report = _lint(r, path="/docs/api")
    (d,) = [d for d in report.diagnostics if d.rule_id == "E002"]
    assert d.evidence["bot"] == "OAI-SearchBot"
    assert d.evidence["rule"] == "Disallow: /docs/" and d.evidence["line"] == 5


def test_wildcard_and_dollar():
    r = (200, robots("wildcard.txt"))
    assert "E002" in ids(_lint(r, path="/guide.html"))
    assert "E002" not in ids(_lint(r, path="/guide.html?x=1"))


def test_robots_4xx_allows_all():
    assert "E002" not in ids(_lint((404, "User-agent: *\nDisallow: /")))


def test_robots_5xx_or_unreachable_disallows_all():
    for status in (503, None):
        report = _lint((status, ""))
        (d,) = [d for d in report.diagnostics if d.rule_id == "E002"]
        assert "unreachable" in d.message
        assert report.rule_status["I003"] is RuleStatus.SKIPPED


def test_locate_rule_prefers_specific_group_and_longest_match():
    text = robots("block_docs_for_oai.txt")
    found = locate_rule(text, "OAI-SearchBot", "/docs/public/x")
    assert found and found["rule"] == "Allow: /docs/public/" and found["line"] == 6


def test_llms_txt_checks():
    def res(status, name=None):
        return TextResource("u", status, llms(name) if name else "")

    assert llms_txt_problem(res(200, "valid.txt")) is None
    assert llms_txt_problem(res(404)) == "missing"
    assert "SPA" in llms_txt_problem(res(200, "spa_fallback.txt"))
    assert "H1" in llms_txt_problem(res(200, "no_h1.txt"))
    assert "links" in llms_txt_problem(res(200, "no_links.txt"))
    assert "unreachable" in llms_txt_problem(TextResource("u", None, error="ConnectError"))
