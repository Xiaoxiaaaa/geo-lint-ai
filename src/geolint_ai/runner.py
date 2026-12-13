"""Orchestration: fetch each target, run the core, assemble the Report."""

from __future__ import annotations

import time
from collections.abc import Callable
from importlib import metadata

from geolint_ai import __version__
from geolint_ai.config import ResolvedConfig
from geolint_ai.core.context import AnalysisContext
from geolint_ai.core.engine import run as run_engine
from geolint_ai.core.inputs import FetchResult
from geolint_ai.core.tokens import Tokenizer
from geolint_ai.errors import GeoLintError
from geolint_ai.models import Report, Severity, Summary, TargetReport, ToolMeta

_DEPS = ("trafilatura", "markdownify", "tiktoken", "beautifulsoup4", "protego")


def tool_meta(encoding: str) -> ToolMeta:
    deps = {}
    for name in _DEPS:
        try:
            deps[name] = metadata.version(name)
        except metadata.PackageNotFoundError:  # pragma: no cover
            deps[name] = "unknown"
    return ToolMeta(version=__version__, encoding=encoding, dependencies=deps)


def exit_code_for(targets: list[TargetReport], fail_on: str) -> int:
    if any(t.error for t in targets):
        return 2
    if fail_on == "never":
        return 0
    limit = Severity(fail_on).rank
    for t in targets:
        if any(d.severity.rank <= limit for d in t.diagnostics):
            return 1
    return 0


def summarize(targets: list[TargetReport], fail_on: str) -> Summary:
    diags = [d for t in targets for d in t.diagnostics]
    return Summary(
        targets=len(targets),
        errors=sum(d.severity is Severity.ERROR for d in diags),
        warnings=sum(d.severity is Severity.WARNING for d in diags),
        info=sum(d.severity is Severity.INFO for d in diags),
        runtime_errors=sum(t.error is not None for t in targets),
        exit_code=exit_code_for(targets, fail_on),
    )


class Runner:
    """Holds per-run state: tokenizer, HTTP client and the per-origin preflight cache."""

    def __init__(self, config: ResolvedConfig, timing: bool = False) -> None:
        self.config = config
        self.timing = timing
        self._tokenizer: Tokenizer | None = None
        self._client = None
        self._preflight = None

    @property
    def tokenizer(self) -> Tokenizer:
        if self._tokenizer is None:
            self._tokenizer = Tokenizer(self.config.encoding)
        return self._tokenizer

    def _http(self):  # type: ignore[no-untyped-def]
        if self._client is None:
            from geolint_ai.fetchers.http import make_client
            from geolint_ai.fetchers.preflight import PreflightCache

            self._client = make_client(self.config.http)
            self._preflight = PreflightCache(self._client, self.config.http)
        return self._client, self._preflight

    def close(self) -> None:
        if self._client is not None:
            self._client.close()

    def fetch(self, target: str) -> FetchResult:
        if target == "-":
            from geolint_ai.fetchers.local import fetch_stdin

            return fetch_stdin()
        if target.startswith(("http://", "https://")):
            from geolint_ai.fetchers.http import fetch_url

            client, _ = self._http()
            return fetch_url(target, client, self.config.http)
        from geolint_ai.fetchers.local import fetch_file

        return fetch_file(target, self.config.preflight.site_root)

    def context(self, fetched: FetchResult) -> AnalysisContext:
        preflight = None
        site_url = self.config.preflight.site_url
        if fetched.kind == "http" or site_url:
            from geolint_ai.fetchers.http import origin_of

            if fetched.kind == "http":
                origin = origin_of(fetched.final_url or fetched.target)
            else:
                origin = origin_of(str(site_url))
            _, cache = self._http()
            preflight = cache.get(origin)
        return AnalysisContext(fetched, self.config, self.tokenizer, preflight=preflight)

    def analyze(self, target: str) -> tuple[TargetReport, AnalysisContext | None]:
        started = time.perf_counter()
        try:
            ctx = self.context(self.fetch(target))
            report = run_engine(ctx, timing=self.timing)
            if self.timing:
                elapsed = int((time.perf_counter() - started) * 1000)
                report = report.model_copy(update={"elapsed_ms": elapsed})
            return report, ctx
        except GeoLintError as exc:
            shown = "<stdin>" if target == "-" else target
            return TargetReport(target=shown, error=str(exc)), None

    def run(
        self,
        targets: list[str],
        on_target: Callable[[TargetReport, AnalysisContext | None], None] | None = None,
    ) -> Report:
        reports = []
        try:
            for t in targets:
                report, ctx = self.analyze(t)
                reports.append(report)
                if on_target:
                    on_target(report, ctx)
        finally:
            self.close()
        return Report(
            tool=tool_meta(self.config.encoding),
            config=self.config,
            targets=reports,
            summary=summarize(reports, self.config.fail_on),
        )
