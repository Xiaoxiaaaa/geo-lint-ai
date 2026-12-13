"""--dump-md / --dump-chunks / --dump-text: the page as an AI pipeline sees it."""

from __future__ import annotations

from geolint_ai.core.context import AnalysisContext


def dump_md(ctx: AnalysisContext, source: str = "auto") -> str:
    if source == "body":
        return ctx.page_markdown
    if source == "main":
        return ctx.main_markdown
    return ctx.chunk_markdown


def dump_text(ctx: AnalysisContext) -> str:
    return ctx.main_text


def dump_chunks(ctx: AnalysisContext) -> str:
    from geolint_ai.rules import rag_chunks

    analysis = rag_chunks.analyze(ctx)
    out = []
    for f in analysis.flags:
        c = f.chunk
        flags = [f"split:{s}" for s in f.split]
        if f.orphan:
            flags.append(f"orphan:{f.orphan}")
        header = (
            f"═══ chunk #{c.index} · tokens [{c.token_start}..{c.token_end}) · "
            f"flags: {', '.join(flags) or '-'} ═══"
        )
        if c.heading_path:
            header += f"\n(section: {' > '.join(c.heading_path)})"
        out.append(f"{header}\n{c.text}")
    return "\n".join(out)
