"""Command-line interface (RFC-0001 section 8)."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any

import typer
from rich.console import Console

from geolint_ai import __version__
from geolint_ai.errors import ConfigError, DependencyMissing, GeoLintError

SUBCOMMANDS = ("setup",)
FORMATS = ("terminal", "json")
LATER_FORMATS = {"sarif": "0.2", "github": "0.2"}

app = typer.Typer(add_completion=False, no_args_is_help=False, rich_markup_mode=None)
setup_app = typer.Typer(add_completion=False, rich_markup_mode=None)

_err = Console(stderr=True, highlight=False)


def _fail(message: str) -> typer.Exit:
    _err.print(f"[bold red]error:[/] {message}")
    return typer.Exit(2)


def _split(values: list[str] | None) -> list[str]:
    out: list[str] = []
    for v in values or []:
        out.extend(p.strip() for p in v.split(",") if p.strip())
    return out


def _rule_ids(refs: list[str], what: str) -> list[str]:
    from geolint_ai.rules import resolve_rule_ref

    ids = []
    for ref in refs:
        rid = resolve_rule_ref(ref)
        if rid is None:
            raise ConfigError(f"{what}: unknown rule {ref!r} (see --list-rules)")
        ids.append(rid)
    return sorted(set(ids))


def _normalise_rules(data: dict[str, Any], source: str) -> None:
    rules = data.get("rules")
    if not isinstance(rules, dict):
        return
    for key in ("ignore", "select"):
        if key in rules:
            rules[key] = _rule_ids(list(rules[key]), f"{source} rules.{key}")
    if "severity" in rules and isinstance(rules["severity"], dict):
        rules["severity"] = {
            _rule_ids([k], f"{source} rules.severity")[0]: v for k, v in rules["severity"].items()
        }


def build_config(
    *,
    profile: str | None,
    config_path: Path | None,
    encoding: str | None,
    fail_on: str | None,
    chunk_size: int | None,
    chunk_overlap: int | None,
    ignore: list[str],
    select: list[str],
    site_url: str | None,
    site_root: str | None,
    user_agent: str | None,
):  # type: ignore[no-untyped-def]
    from geolint_ai import config_file
    from geolint_ai.config import _deep_merge, resolve_config

    path = config_path or config_file.find_config(Path.cwd())
    file_data: dict[str, Any] = config_file.load(path) if path else {}
    _normalise_rules(file_data, str(path))

    cli: dict[str, Any] = {}
    if encoding:
        cli["encoding"] = encoding
    if fail_on:
        cli["fail_on"] = fail_on
    chunking = {
        k: v for k, v in (("size", chunk_size), ("overlap", chunk_overlap)) if v is not None
    }
    if chunking:
        cli["chunking"] = chunking
    rules: dict[str, Any] = {}
    if ignore:
        merged = [*file_data.get("rules", {}).get("ignore", []), *_rule_ids(ignore, "--ignore")]
        rules["ignore"] = sorted(set(merged))
    if select:
        rules["select"] = _rule_ids(select, "--select")
    if rules:
        cli["rules"] = rules
    pre = {k: v for k, v in (("site_url", site_url), ("site_root", site_root)) if v}
    if pre:
        cli["preflight"] = pre
    if user_agent:
        cli["http"] = {"user_agent": user_agent}

    profile_name = profile or file_data.pop("profile", None)
    file_data.pop("profile", None)
    return resolve_config(profile_name, _deep_merge(file_data, cli))


def _list_rules(console: Console) -> None:
    from geolint_ai.rules import all_rules

    for r in all_rules():
        note = "" if r.implemented else f"  (v{r.since})"
        needs = ",".join(sorted(c.value for c in r.needs)) or "-"
        console.print(
            f"{r.id}  {r.name:<24} {r.default_severity.value:<8} "
            f"needs={needs:<7} {r.summary}{note}",
            highlight=False,
            soft_wrap=True,
        )


def _explain(console: Console, ref: str) -> None:
    from geolint_ai.rules import REGISTRY, resolve_rule_ref

    rid = resolve_rule_ref(ref)
    if rid is None:
        raise _fail(f"unknown rule {ref!r} (see --list-rules)")
    r = REGISTRY[rid]
    console.print(f"[bold]{r.id} {r.name}[/] ({r.default_severity.value}, since v{r.since})")
    console.print(f"\n{r.summary}\n\n[bold]How it is computed[/]\n{r.explain}")
    console.print(f"\n[bold]How to fix[/]\n{r.fix}\n\n{r.help_url}", highlight=False)


def _write(text: str, output: Path | None) -> None:
    if output is None:
        sys.stdout.write(text)
        sys.stdout.flush()
    else:
        output.write_text(text, encoding="utf-8")


@app.command(
    help="Lint HTML pages for AI readability. TARGETS: URLs, files, globs, directories, "
    "or '-' for stdin.",
    context_settings={"help_option_names": ["-h", "--help"]},
)
def lint(
    targets: list[str] = typer.Argument(None, metavar="[TARGETS]...", show_default=False),
    stdin: bool = typer.Option(False, "--stdin", help="Read HTML from stdin (same as '-')."),
    site_url: str = typer.Option(
        None, "--site-url", help="Site root URL for robots.txt / llms.txt checks in local mode."
    ),
    site_root: str = typer.Option(
        None, "--site-root", help="Directory that maps to the site root, e.g. dist."
    ),
    render: bool = typer.Option(False, "--render", help="Render with Playwright (v0.2)."),
    user_agent: str = typer.Option(
        None,
        "--user-agent",
        help="User-Agent or alias: oai-searchbot, claude-searchbot, perplexitybot, ...",
    ),
    profile: str = typer.Option(
        None, "-p", "--profile", help="rag-512 (default) | long-context | strict"
    ),
    config_path: Path = typer.Option(
        None,
        "-c",
        "--config",
        help="Config file (default: nearest .geolint.toml or [tool.geolint]).",
    ),
    encoding: str = typer.Option(None, "--encoding", help="o200k_base (default) | cl100k_base"),
    chunk_size: int = typer.Option(None, "--chunk-size", help="Chunk window in tokens."),
    chunk_overlap: int = typer.Option(None, "--chunk-overlap", help="Chunk overlap in tokens."),
    ignore: list[str] = typer.Option(
        None, "--ignore", help="Rules to skip, comma-separated ids or names."
    ),
    select: list[str] = typer.Option(None, "--select", help="Only run these rules."),
    fmt: str = typer.Option("terminal", "-f", "--format", help="terminal | json"),
    output: Path = typer.Option(None, "-o", "--output", help="Write the report to a file."),
    fail_on: str = typer.Option(None, "--fail-on", help="error (default) | warning | info | never"),
    dump_md: bool = typer.Option(
        False, "--dump-md", help="Print the Markdown an AI pipeline sees."
    ),
    md_source: str = typer.Option("auto", "--md-source", help="For --dump-md: auto | main | body"),
    dump_chunks: bool = typer.Option(
        False, "--dump-chunks", help="Print the simulated RAG chunks."
    ),
    dump_text: bool = typer.Option(False, "--dump-text", help="Print the extracted main text."),
    quiet: bool = typer.Option(False, "-q", "--quiet", help="Only show errors."),
    verbose: bool = typer.Option(False, "-v", "--verbose", help="Show metrics and skipped rules."),
    no_color: bool = typer.Option(False, "--no-color", help="Disable colour."),
    list_rules: bool = typer.Option(False, "--list-rules", help="List all rules."),
    explain: str = typer.Option(None, "--explain", metavar="RULE", help="Explain a rule."),
    print_schema: bool = typer.Option(
        False, "--print-schema", help="Print the JSON report schema."
    ),
    timing: bool = typer.Option(False, "--timing", help="Include timings in JSON output."),
    version: bool = typer.Option(False, "--version", help="Show the version."),
) -> None:
    console = Console(no_color=no_color, highlight=False)
    if version:
        console.print(f"geo-lint {__version__}")
        raise typer.Exit(0)
    if list_rules:
        _list_rules(console)
        raise typer.Exit(0)
    if explain:
        _explain(console, explain)
        raise typer.Exit(0)
    if print_schema:
        from geolint_ai.reporters import json_rep

        _write(json_rep.schema(), output)
        raise typer.Exit(0)

    if fmt in LATER_FORMATS:
        raise _fail(f"--format {fmt} arrives in v{LATER_FORMATS[fmt]}")
    if fmt not in FORMATS:
        raise _fail(f"unknown format {fmt!r} (choose from {', '.join(FORMATS)})")
    if md_source not in ("auto", "main", "body"):
        raise _fail("--md-source must be auto, main or body")
    if sum([dump_md, dump_chunks, dump_text]) > 1:
        raise _fail("use only one of --dump-md, --dump-chunks, --dump-text")
    if render:
        try:
            import playwright  # noqa: F401
        except ImportError:
            raise _fail(
                str(
                    DependencyMissing(
                        "--render needs Playwright: pip install 'geo-lint-ai[browser]' && "
                        "playwright install chromium"
                    )
                )
            ) from None
        raise _fail("--render (E001 / W007) arrives in v0.2")

    raw_targets = list(targets or [])
    if stdin:
        raw_targets.append("-")
    if not raw_targets:
        raise _fail("no targets given (try `geo-lint --help`)")
    if raw_targets.count("-") > 1:
        raise _fail("stdin ('-') can only be read once")

    try:
        cfg = build_config(
            profile=profile,
            config_path=config_path,
            encoding=encoding,
            fail_on=fail_on,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            ignore=_split(ignore),
            select=_split(select),
            site_url=site_url,
            site_root=site_root,
            user_agent=user_agent,
        )
        from geolint_ai.fetchers.local import expand_targets

        expanded = expand_targets(raw_targets)
    except GeoLintError as exc:
        raise _fail(str(exc)) from None

    from geolint_ai.runner import Runner

    runner = Runner(cfg, timing=timing)
    started = time.perf_counter()

    if dump_md or dump_chunks or dump_text:
        from geolint_ai.reporters import dump

        pieces: list[str] = []

        def on_target(report, ctx) -> None:  # type: ignore[no-untyped-def]
            if ctx is None:
                _err.print(f"[bold red]error:[/] {report.error}")
                return
            if dump_md:
                body = dump.dump_md(ctx, md_source)
            elif dump_chunks:
                body = dump.dump_chunks(ctx)
            else:
                body = dump.dump_text(ctx)
            header = f"==> {report.target} <==\n" if len(expanded) > 1 else ""
            pieces.append(header + body.rstrip("\n") + "\n")

        report = runner.run(expanded, on_target=on_target)
        _write("\n".join(pieces), output)
        raise typer.Exit(2 if report.summary.runtime_errors else 0)

    report = runner.run(expanded)
    elapsed = int((time.perf_counter() - started) * 1000)
    if fmt == "json":
        from geolint_ai.reporters import json_rep

        _write(json_rep.render(report), output)
    else:
        from geolint_ai.reporters import terminal

        if output is not None:
            with output.open("w", encoding="utf-8") as fh:
                terminal.render(
                    report,
                    Console(file=fh, no_color=True, width=120),
                    quiet=quiet,
                    verbose=verbose,
                    elapsed_ms=elapsed,
                )
        else:
            terminal.render(report, console, quiet=quiet, verbose=verbose, elapsed_ms=elapsed)
    raise typer.Exit(report.summary.exit_code)


@setup_app.command(
    help="Download a tiktoken encoding into the geo-lint cache for offline / CI use.",
    context_settings={"help_option_names": ["-h", "--help"]},
)
def setup(
    encoding: str = typer.Option("o200k_base", "--encoding", help="o200k_base | cl100k_base"),
) -> None:
    from geolint_ai.core import tokens

    if encoding not in tokens.ENCODINGS:
        raise _fail(f"unsupported encoding {encoding!r}")
    bundled = tokens.BUNDLED_DIR / f"{encoding}.tiktoken"
    if bundled.is_file():
        _err.print(f"{encoding} is bundled with geo-lint; nothing to download.")
        raise typer.Exit(0)
    target = tokens.cache_dir() / f"{encoding}.tiktoken"
    if target.is_file() and tokens.sha256_ok(target.read_bytes(), encoding):
        _err.print(f"{encoding} already cached at {target}")
        raise typer.Exit(0)
    import httpx

    url = tokens.ENCODINGS[encoding]["url"]
    _err.print(f"downloading {url}")
    try:
        resp = httpx.get(url, timeout=60, follow_redirects=True)
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        raise _fail(f"download failed: {exc}") from None
    if not tokens.sha256_ok(resp.content, encoding):
        raise _fail("downloaded file does not match the expected SHA-256; not saved")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    tmp.write_bytes(resp.content)
    tmp.replace(target)
    _err.print(f"saved {encoding} to {target}")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    sub = args[0] if args and args[0] in SUBCOMMANDS else None
    command = setup_app if sub == "setup" else app
    prog = "geo-lint setup" if sub else "geo-lint"
    try:
        command(args[1:] if sub else args, prog_name=prog, standalone_mode=True)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 2)
    return 0
