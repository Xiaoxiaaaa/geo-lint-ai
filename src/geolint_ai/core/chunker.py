"""RAG chunking simulator (RFC-0001 section 4.4)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from geolint_ai.core.tokens import Tokenizer

_MD_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")


@dataclass(frozen=True)
class Chunk:
    index: int
    token_start: int
    token_end: int
    text: str
    heading_path: tuple[str, ...] = field(default=())


def _fixed_windows(ids: list[int], size: int, overlap: int) -> list[tuple[int, list[int]]]:
    stride = size - overlap
    return [(s, ids[s : s + size]) for s in range(0, max(len(ids) - overlap, 1), stride)]


def chunk_fixed(text: str, tok: Tokenizer, size: int, overlap: int) -> list[Chunk]:
    if not 0 <= overlap < size:
        raise ValueError("require 0 <= overlap < size")
    ids = tok.encode(text)
    return [
        Chunk(index=i, token_start=s, token_end=s + len(w), text=tok.decode(w))
        for i, (s, w) in enumerate(_fixed_windows(ids, size, overlap))
    ]


def _sections(text: str) -> list[tuple[tuple[str, ...], str]]:
    """Split Markdown into (heading_path, section_text) blocks at ATX headings."""
    sections: list[tuple[tuple[str, ...], list[str]]] = []
    path: list[tuple[int, str]] = []
    current: list[str] = []
    in_fence = False
    for line in text.splitlines(keepends=True):
        if re.match(r"^\s{0,3}(```|~~~)", line):
            in_fence = not in_fence
        m = None if in_fence else _MD_HEADING.match(line.rstrip("\n"))
        if m:
            if current:
                sections.append((tuple(t for _, t in path), current))
            level = len(m.group(1))
            path = [p for p in path if p[0] < level] + [(level, m.group(2))]
            current = [line]
        else:
            current.append(line)
    if current:
        sections.append((tuple(t for _, t in path), current))
    return [(p, "".join(lines)) for p, lines in sections]


def chunk_markdown(text: str, tok: Tokenizer, size: int, overlap: int) -> list[Chunk]:
    """Split at headings first, then apply the fixed window inside each section."""
    chunks: list[Chunk] = []
    offset = 0
    for path, section in _sections(text) or [((), "")]:
        ids = tok.encode(section)
        for s, w in _fixed_windows(ids, size, overlap):
            if not w and chunks:
                continue
            chunks.append(
                Chunk(
                    index=len(chunks),
                    token_start=offset + s,
                    token_end=offset + s + len(w),
                    text=tok.decode(w),
                    heading_path=path,
                )
            )
        offset += len(ids)
    return chunks


def chunk(text: str, tok: Tokenizer, size: int, overlap: int, strategy: str) -> list[Chunk]:
    if strategy == "markdown":
        return chunk_markdown(text, tok, size, overlap)
    return chunk_fixed(text, tok, size, overlap)
