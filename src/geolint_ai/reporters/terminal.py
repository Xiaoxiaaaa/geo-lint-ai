"""Rich terminal report (RFC-0001 section 8.3)."""

from __future__ import annotations

from typing import Any

from rich.console import Console
from rich.markup import escape

from geolint_ai.models import Diagnostic, Report, RuleStatus, Severity, TargetReport

_STYLE = {Severity.ERROR: "bold red", Severity.WARNING: "yellow", Severity.INFO: "cyan"}
_MAX_DETAIL = 5


def _detail_lines(d: Diagnostic) -> list[str]:
    ev: dict[str, Any] = d.evidence
    lines: list[str] = []
    loc = d.location
    if loc and (loc.line is not None or loc.selector):
        where = f"L{loc.line}" if loc.line is not None else ""
        extra = ""
        if "reasons" in ev:
            extra = f"   reasons: {', '.join(ev['reasons'])}"
        elif ev.get("previous"):
            p = ev["previous"]
            extra = f'   previous: L{p["line"]} H{p["level"]} "{p["text"][:50]}"'
        lines.append(f"{where}  {loc.selector or ''}{extra}".strip())
    for c in ev.get("chunks", [])[:_MAX_DETAIL] if isinstance(ev.get("chunks"), list) else []:
        a, b = c["tokens"]
        lines.append(
            f'chunk #{c["index"]} [{a}..{b})  "{c["preview"][:60]}"  {", ".join(c["reasons"])}'
        )
    if isinstance(ev.get("chunks"), list) and len(ev["chunks"]) > _MAX_DETAIL:
        lines.append(f"... {len(ev['chunks']) - _MAX_DETAIL} more (see --dump-chunks / JSON)")
    for n in ev.get("top_noise", []):
        lines.append(f"{n['tokens']:>5} tok  L{n['line']}  {n['selector']}")
    if "rule" in ev and "line" in ev:
        group = ", ".join(ev.get("user_agents", []))
        lines.append(f"robots.txt L{ev['line']}: {ev['rule']}  (group: {group})")
    for m in ev.get("empty_mount_points", [])[1:_MAX_DETAIL]:  # first one is the location
        lines.append(f"L{m['line']}  {m['element']} is empty")
    for text in ev.get("noscript", [])[:2]:
        lines.append(f'<noscript> "{text[:80]}"')
    return lines


def _metrics_line(t: TargetReport) -> str:
    m = t.metrics
    if m is None:
        return ""
    parts = [f"Tokens {m.tokens_main}/{m.tokens_all_visible}"]
    if m.snr is not None:
        parts.append(f"SNR {m.snr:.2f}")
    if m.table_expected:
        parts.append(f"Tables {m.table_retained}/{m.table_expected}")
    if m.chunk_count:
        parts.append(f"Chunks {m.chunk_count}")
    if m.rag_integrity is not None:
        parts.append(f"Integrity {m.rag_integrity:.2f}")
    if m.fact_density is not None:
        parts.append(f"FactDensity {m.fact_density:.1f}")
    return " · ".join(parts)


def render(
    report: Report,
    console: Console,
    *,
    quiet: bool = False,
    verbose: bool = False,
    elapsed_ms: int | None = None,
) -> None:
    cfg = report.config
    console.print(
        f"[bold]geo-lint {report.tool.version}[/] · "
        f"profile={cfg.profile} · encoding={cfg.encoding}",
        highlight=False,
    )
    for t in report.targets:
        console.print()
        console.print(f"[bold underline]{escape(t.target)}[/]", highlight=False)
        if t.error:
            console.print(f"  [bold red]runtime error[/]  {escape(t.error)}", highlight=False)
            continue
        shown = [d for d in t.diagnostics if not quiet or d.severity is Severity.ERROR]
        width = max((len(d.rule_name) for d in shown), default=0)
        for d in shown:
            style = _STYLE[d.severity]
            console.print(
                f"  [{style}]{d.rule_id}[/]  {d.rule_name:<{width}}   {escape(d.message)}",
                highlight=False,
            )
            for line in _detail_lines(d):
                console.print(f"        [dim]└─[/] {escape(line)}", highlight=False)
        if not shown:
            console.print("  [green]no problems[/]")
        if t.metrics and t.metrics.chunk_source_reason and not quiet:
            console.print(f"  [dim]note: {escape(t.metrics.chunk_source_reason)}[/]")
        if not quiet:
            console.print()
            console.print(f"  [dim]Metrics[/]  {_metrics_line(t)}", highlight=False)
        if verbose:
            skipped = {k: v for k, v in t.skip_reasons.items()}
            for rid, status in t.rule_status.items():
                if status is RuleStatus.SKIPPED:
                    console.print(f"  [dim]skipped {rid}: {skipped.get(rid, '')}[/]")
            if t.metrics:
                for key, value in t.metrics.model_dump().items():
                    if key != "heading_outline":
                        console.print(f"  [dim]{key} = {value}[/]")
    s = report.summary
    problems = s.errors + s.warnings + s.info
    mark = "[bold red]✖[/]" if (s.exit_code or problems) else "[bold green]✔[/]"
    files = f"{s.targets} target" + ("s" if s.targets != 1 else "")
    tail = f" · {elapsed_ms}ms" if elapsed_ms is not None else ""
    rt = f" · {s.runtime_errors} runtime error(s)" if s.runtime_errors else ""
    console.print()
    console.print(
        f"{mark} {problems} problem{'s' if problems != 1 else ''} "
        f"({s.errors} errors, {s.warnings} warnings, {s.info} info) · {files}{rt}{tail}",
        highlight=False,
    )
