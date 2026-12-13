from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from geolint_ai.config import ResolvedConfig, resolve_config
from geolint_ai.core.context import AnalysisContext
from geolint_ai.core.engine import run
from geolint_ai.core.inputs import FetchResult, PreflightResult, TextResource
from geolint_ai.core.tokens import Tokenizer
from geolint_ai.models import TargetReport

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_html(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def tokenizer() -> Tokenizer:
    return Tokenizer("o200k_base")


def make_ctx(
    html: str,
    *,
    config: ResolvedConfig | None = None,
    profile: str | None = None,
    overrides: dict[str, Any] | None = None,
    kind: str = "file",
    status: int | None = None,
    truncated: bool = False,
    site_path: str = "/",
    robots: tuple[int | None, str] | None = None,
    llms: tuple[int | None, str] | None = None,
) -> AnalysisContext:
    cfg = config or resolve_config(profile, overrides)
    fetch = FetchResult(
        target="page.html" if kind != "http" else "https://example.com" + site_path,
        kind=kind,
        html=html,
        byte_count=len(html.encode()),
        status=status if status is not None else (200 if kind == "http" else None),
        truncated=truncated,
        site_path=site_path,
        final_url="https://example.com" + site_path if kind == "http" else None,
    )
    preflight = None
    if robots is not None or llms is not None:
        r_status, r_text = robots or (404, "")
        l_status, l_text = llms or (404, "")
        preflight = PreflightResult(
            origin="https://example.com",
            robots=TextResource("https://example.com/robots.txt", r_status, r_text),
            llms=TextResource("https://example.com/llms.txt", l_status, l_text),
        )
    return AnalysisContext(fetch, cfg, Tokenizer(cfg.encoding), preflight=preflight)


def lint(html: str, **kwargs: Any) -> TargetReport:
    return run(make_ctx(html, **kwargs))


def ids(report: TargetReport) -> list[str]:
    return [d.rule_id for d in report.diagnostics]


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-snapshots",
        action="store_true",
        default=False,
        help="Rewrite tests/snapshots/*.json from the current output.",
    )
