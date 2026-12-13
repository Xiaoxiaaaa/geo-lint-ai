"""Rule scheduling, severity mapping and per-target report assembly."""

from __future__ import annotations

from geolint_ai.config import ResolvedConfig
from geolint_ai.core import dom
from geolint_ai.core.context import AnalysisContext
from geolint_ai.models import (
    Diagnostic,
    FetchMeta,
    Metrics,
    RuleStatus,
    Severity,
    TargetReport,
)
from geolint_ai.rules.base import CAPABILITY_HINT, Capability, Rule, SkipRule, all_rules

CHUNK_RULES = {"W005", "W006", "W008"}


def available_capabilities(ctx: AnalysisContext) -> set[Capability]:
    caps: set[Capability] = set()
    if ctx.preflight is not None:
        caps.add(Capability.SITE)
    if ctx.fetch.kind == "http":
        caps.add(Capability.HTTP)
    if ctx.rendered_html is not None:
        caps.add(Capability.RENDER)
    return caps


def enabled_rule_ids(config: ResolvedConfig) -> set[str]:
    """Rule ids after --select / ignore (both already normalised to ids)."""
    ids = {r.id for r in all_rules()}
    if config.rules.select:
        ids &= set(config.rules.select)
    return ids - set(config.rules.ignore)


def final_severity(rule: Rule, config: ResolvedConfig) -> Severity:
    override = config.rules.severity.get(rule.id)
    if override is not None:
        return Severity(override)
    sev = rule.default_severity
    if config.escalate_warnings and sev is Severity.WARNING:
        return Severity.ERROR
    return sev


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


def compute_metrics(ctx: AnalysisContext, enabled: set[str], blocked: bool) -> Metrics:
    """Metrics are reported even when no rule fires (trend tracking).

    Expensive groups (chunking, tables) are only computed when one of their
    rules is enabled, so --select stays cheap.
    """
    jsonld = dom.jsonld_types(ctx.jsonld_blocks)
    if blocked:
        return Metrics(jsonld_types_raw=jsonld)
    from geolint_ai.rules import markdown, snr

    data: dict[str, object] = {
        "tokens_main": ctx.tokens_main,
        "tokens_all_visible": ctx.tokens_all_visible,
        "snr": _r(snr.snr(ctx)) if ctx.tokens_all_visible >= 100 else None,
        "jsonld_types_raw": jsonld,
    }
    if ctx.tokens_main > 0:
        data["fact_density"] = _r(snr.fact_density(ctx)[0])
    if "W003" in enabled:
        results = markdown.table_results(ctx)
        data["table_expected"] = len(results)
        data["table_retained"] = sum(r.ok for r in results)
        data["table_retention"] = _r(sum(r.ok for r in results) / len(results)) if results else None
    data["heading_outline"] = [(h.level, h.text[:120]) for h in markdown.headings(ctx)]
    if enabled & CHUNK_RULES:
        from geolint_ai.rules import rag_chunks

        a = rag_chunks.analyze(ctx)
        source, reason = ctx.chunk_source
        data.update(
            chunk_source=source,
            chunk_source_reason=reason,
            chunk_count=a.n,
            rag_split_rate=_r(a.split_rate) if a.n >= 2 else None,
            rag_orphan_rate=_r(a.orphan_rate) if a.n >= 2 else None,
            rag_integrity=_r(a.integrity) if a.n >= 2 else None,
        )
    return Metrics.model_validate(data)


def run(ctx: AnalysisContext, timing: bool = False) -> TargetReport:
    from geolint_ai.rules.fetch import fetch_blocked

    config = ctx.config
    enabled = enabled_rule_ids(config)
    caps = available_capabilities(ctx)
    blocked, _ = fetch_blocked(ctx)

    status: dict[str, RuleStatus] = {}
    skip_reasons: dict[str, str] = {}
    diagnostics: list[Diagnostic] = []

    for rule in all_rules():
        if rule.id not in enabled:
            status[rule.id] = RuleStatus.DISABLED
            continue
        missing = sorted((c for c in rule.needs if c not in caps), key=lambda c: c.value)
        if missing:
            status[rule.id] = RuleStatus.SKIPPED
            skip_reasons[rule.id] = CAPABILITY_HINT[missing[0]]
            continue
        if not rule.implemented:
            status[rule.id] = RuleStatus.SKIPPED
            skip_reasons[rule.id] = f"available from v{rule.since}"
            continue
        if blocked and rule.content:
            status[rule.id] = RuleStatus.SKIPPED
            skip_reasons[rule.id] = "fetch-blocked"
            continue
        try:
            found = list(rule.check(ctx))
        except SkipRule as skip:
            status[rule.id] = RuleStatus.SKIPPED
            skip_reasons[rule.id] = skip.reason
            continue
        sev = final_severity(rule, config)
        diagnostics.extend(d.model_copy(update={"severity": sev}) for d in found)
        status[rule.id] = RuleStatus.FAILED if found else RuleStatus.PASSED

    diagnostics.sort(key=Diagnostic.sort_key)
    f = ctx.fetch
    return TargetReport(
        target=f.target,
        final_url=f.final_url,
        fetch=FetchMeta(
            kind=f.kind,
            status=f.status,
            bytes=f.byte_count,
            content_type=f.content_type,
            truncated=f.truncated,
            elapsed_ms=f.elapsed_ms if timing else None,
        ),
        metrics=compute_metrics(ctx, enabled, blocked),
        rule_status=status,
        skip_reasons=skip_reasons,
        diagnostics=diagnostics,
    )
