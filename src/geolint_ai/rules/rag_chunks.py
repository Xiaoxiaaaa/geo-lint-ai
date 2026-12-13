"""W005 rag-broken-structure, W006 rag-orphan-chunk, W008 rag-low-integrity (RFC 5.5)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from geolint_ai.core.chunker import Chunk
from geolint_ai.core.context import AnalysisContext
from geolint_ai.models import Diagnostic, Location, Severity
from geolint_ai.rules.base import Rule, SkipRule, register
from geolint_ai.rules.patterns import (
    MD_FENCE_LINE,
    MD_HEADING_LINE,
    MD_TABLE_DELIM,
    MD_TABLE_ROW,
    SENTENCE_END,
    ZH_EXCLUDE,
    pronoun_regex,
)


@dataclass
class ChunkFlags:
    chunk: Chunk
    split: list[str] = field(default_factory=list)  # "code" | "table"
    orphan: str | None = None  # the pronoun that opened the first full sentence


@dataclass
class ChunkAnalysis:
    flags: list[ChunkFlags]

    @property
    def n(self) -> int:
        return len(self.flags)

    @property
    def split_rate(self) -> float:
        return sum(bool(f.split) for f in self.flags) / max(1, self.n)

    @property
    def orphan_rate(self) -> float:
        return sum(f.orphan is not None for f in self.flags) / max(1, self.n)

    @property
    def integrity(self) -> float:
        return 1 - (0.6 * self.split_rate + 0.4 * self.orphan_rate)


def _table_split(c: Chunk) -> bool:
    """A continuation chunk that opens in the middle of a table.

    RFC 5.5.1 says "has table rows but no delimiter row". Read literally that
    also flags headerless tables (trafilatura renders them without a delimiter)
    wherever they sit, which is a conversion issue rather than a chunking one.
    So we only count a delimiter-less table block that starts the chunk
    (ignoring a partial first line); chunk 0 cannot be a continuation.
    """
    if c.index == 0:
        return False
    lines = c.text.splitlines()
    if not any(MD_TABLE_ROW.match(ln) for ln in lines):
        return False
    if any("-" in ln and MD_TABLE_DELIM.match(ln) for ln in lines):
        return False
    # The first line may be a partial row whose leading "|" was cut off.
    first = lines[0]
    if MD_TABLE_ROW.match(first) or first.rstrip().endswith("|"):
        return True
    # Otherwise the partial first line is prose; look at the next non-blank line.
    rest = [ln for ln in lines[1:] if ln.strip()]
    return bool(rest) and bool(MD_TABLE_ROW.match(rest[0])) and not first.strip()


def _code_split(c: Chunk) -> bool:
    return len(MD_FENCE_LINE.findall(c.text)) % 2 == 1


def first_full_sentence(c: Chunk) -> str | None:
    text = c.text
    if c.index > 0:
        m = SENTENCE_END.search(text)
        if m is None:
            return None
        text = text[m.end() :]
    text = text.lstrip()
    return text or None


def _orphan(c: Chunk, pronouns: re.Pattern[str]) -> str | None:
    if MD_HEADING_LINE.search(c.text):
        return None
    sentence = first_full_sentence(c)
    if sentence is None or sentence.startswith(ZH_EXCLUDE):
        return None
    m = pronouns.match(sentence)
    return m.group(0) if m else None


def analyze(ctx: AnalysisContext) -> ChunkAnalysis:
    cached = ctx.__dict__.get("_chunk_analysis")
    if cached is not None:
        return cached
    pronouns = pronoun_regex(ctx.config.rules.orphan.extra_pronouns)
    flags = []
    for c in ctx.chunks:
        f = ChunkFlags(chunk=c)
        if _code_split(c):
            f.split.append("code")
        if _table_split(c):
            f.split.append("table")
        f.orphan = _orphan(c, pronouns)
        flags.append(f)
    result = ChunkAnalysis(flags)
    ctx.__dict__["_chunk_analysis"] = result
    return result


def _preview(c: Chunk, n: int = 80) -> str:
    return " ".join(c.text.split())[:n]


def _chunk_ref(f: ChunkFlags, reasons: list[str]) -> dict[str, Any]:
    c = f.chunk
    return {
        "index": c.index,
        "tokens": [c.token_start, c.token_end],
        "preview": _preview(c),
        "reasons": reasons,
    }


def _require_chunks(ctx: AnalysisContext) -> ChunkAnalysis:
    a = analyze(ctx)
    if a.n < 2:
        raise SkipRule("fewer_than_2_chunks")
    return a


@register
class RagBrokenStructure(Rule):
    id = "W005"
    name = "rag-broken-structure"
    default_severity = Severity.WARNING
    summary = "RAG chunks that cut a code block or a table in half."
    explain = (
        "A chunk is split if it has an odd number of code fences, or if it opens in the "
        "middle of a table (table rows at the start of a continuation chunk, no "
        "delimiter row). R_split = split / n; triggers when R_split > max_split_rate (0)."
    )
    fix = "Break long tables and code blocks into smaller pieces, each under its own heading."

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:
        a = _require_chunks(ctx)
        threshold = ctx.config.thresholds.max_split_rate
        if a.split_rate <= threshold:
            return []
        bad = [f for f in a.flags if f.split]
        return [
            self.diag(
                f"{len(bad)} of {a.n} chunks cut a code block or table "
                f"(split rate {a.split_rate:.2f} > {threshold:.2f})",
                metric=a.split_rate,
                threshold=threshold,
                location=Location(chunk_index=bad[0].chunk.index),
                evidence={"chunks": [_chunk_ref(f, [f"split:{s}" for s in f.split]) for f in bad]},
            )
        ]


@register
class RagOrphanChunk(Rule):
    id = "W006"
    name = "rag-orphan-chunk"
    default_severity = Severity.WARNING
    summary = "RAG chunks with no heading that open with a vague pronoun."
    explain = (
        "A chunk is an orphan if it has no Markdown heading line and its first complete "
        "sentence (after skipping the partial sentence a token boundary leaves) starts "
        "with a referring word (It, This, These, ...; 它, 该, 这些, 上述, ...). "
        "R_orphan = orphans / n; triggers when R_orphan > max_orphan_rate (0.20)."
    )
    fix = (
        "Add sub-headings more often, and name the subject in the first sentence of key paragraphs."
    )

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:
        a = _require_chunks(ctx)
        threshold = ctx.config.thresholds.max_orphan_rate
        if a.orphan_rate <= threshold:
            return []
        bad = [f for f in a.flags if f.orphan is not None]
        return [
            self.diag(
                f"{len(bad)} of {a.n} chunks are orphaned "
                f"(orphan rate {a.orphan_rate:.2f} > {threshold:.2f})",
                metric=a.orphan_rate,
                threshold=threshold,
                location=Location(chunk_index=bad[0].chunk.index),
                evidence={"chunks": [_chunk_ref(f, [f"orphan:{f.orphan}"]) for f in bad]},
            )
        ]


@register
class RagLowIntegrity(Rule):
    id = "W008"
    name = "rag-low-integrity"
    default_severity = Severity.WARNING
    summary = "Aggregate RAG chunk integrity gate (for CI)."
    explain = (
        "Integrity = 1 - (0.6 * R_split + 0.4 * R_orphan); triggers when < "
        "min_rag_integrity (0.80). W005/W006 give the per-chunk detail; teams that find "
        "them noisy can ignore them and keep only W008."
    )
    fix = "See W005 and W006."

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:
        a = _require_chunks(ctx)
        threshold = ctx.config.thresholds.min_rag_integrity
        if a.integrity >= threshold:
            return []
        return [
            self.diag(
                f"RAG integrity {a.integrity:.2f} < {threshold:.2f} "
                f"(split {a.split_rate:.2f}, orphan {a.orphan_rate:.2f}, {a.n} chunks)",
                metric=a.integrity,
                threshold=threshold,
                evidence={
                    "split_rate": round(a.split_rate, 4),
                    "orphan_rate": round(a.orphan_rate, 4),
                    "chunks": a.n,
                },
            )
        ]
