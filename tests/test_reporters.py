from conftest import FIXTURES
from rich.console import Console

from geolint_ai.config import resolve_config
from geolint_ai.reporters import terminal
from geolint_ai.runner import Runner


def _render(*names, **kw):
    report = Runner(resolve_config()).run([str(FIXTURES / n) for n in names])
    console = Console(record=True, width=200, no_color=True)
    terminal.render(report, console, **kw)
    return console.export_text()


def test_terminal_layout():
    text = _render("div_grid_table.html", "heading_skip.html")
    assert "W003  md-table-collapsed" in text
    assert "reasons: aria-pseudo-table" in text
    assert 'previous: L7 H2 "Plans"' in text
    assert "Metrics" in text
    assert "✖ 4 problems (0 errors, 4 warnings, 0 info) · 2 targets" in text


def test_quiet_and_verbose():
    quiet = _render("heading_skip.html", quiet=True)
    assert "W004" not in quiet and "Metrics" not in quiet
    verbose = _render("clean_article.html", verbose=True)
    assert "skipped E002: requires a URL target or --site-url" in verbose
    assert "tokens_main =" in verbose
