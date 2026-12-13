"""Shared regular expressions and word lists (RFC-0001 sections 5.3.2, 5.5)."""

from __future__ import annotations

import re

# --- Markdown structure -----------------------------------------------------

MD_HEADING_LINE = re.compile(r"^#{1,6}\s", re.M)
MD_FENCE_LINE = re.compile(r"^\s{0,3}(?:`{3,}|~{3,})", re.M)
MD_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
# GFM delimiter row: at least one '-' per cell.
MD_TABLE_DELIM = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")

# --- Orphan-chunk pronouns ----------------------------------------------------

EN_PRONOUNS = (
    "It",
    "This",
    "That",
    "These",
    "Those",
    "They",
    "Its",
    "Their",
    "Such",
    "The above",
    "As mentioned",
    "As a result",
)
# Single characters 这/此/其 are deliberately absent: as prefixes they match
# 此外 / 其他 / 这款产品 far too often. Connectives (因此, 所以) are not pronouns.
ZH_PRONOUNS = (
    "它",
    "它们",
    "该",
    "这些",
    "这个",
    "这种",
    "这里",
    "上述",
    "其中",
    "他们",
    "前者",
    "后者",
)
ZH_EXCLUDE = ("此外", "其他", "其实", "该公司")

SENTENCE_END = re.compile(r"[.!?。！？]|\n\n")


def _is_ascii_word(word: str) -> bool:
    return all(ord(c) < 128 for c in word)


def pronoun_regex(extra: list[str] | tuple[str, ...] = ()) -> re.Pattern[str]:
    """Case-sensitive, start-anchored matcher. ASCII words need a word boundary."""
    words = sorted({*EN_PRONOUNS, *ZH_PRONOUNS, *extra}, key=lambda w: (-len(w), w))
    alts = []
    for w in words:
        if _is_ascii_word(w):
            alts.append(re.escape(w) + r"(?![A-Za-z0-9_])")
        else:
            alts.append(re.escape(w))
    return re.compile(r"^(?:" + "|".join(alts) + ")")


# --- Fact signals (applied in this order; earlier matches consume text) -------

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_ZH_NUM = r"[零〇一二两三四五六七八九十百千万亿]+"
_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
    r"|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
)

FACT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "percent",
        re.compile(rf"(?<![\w.])(?:{_NUM})\s?%|百分之{_ZH_NUM}"),
    ),
    (
        "currency",
        re.compile(
            rf"[$€£¥￥]\s?(?:{_NUM})(?:\s?[kKmMbB](?![a-zA-Z]))?"
            rf"|\b(?:USD|EUR|GBP|CNY|RMB|JPY)\s?(?:{_NUM})"
            rf"|(?:{_NUM})\s?(?:USD|EUR|GBP|CNY|RMB|JPY)\b"
            rf"|(?:{_NUM}|{_ZH_NUM})\s?(?:万|亿)?(?:元|美元|欧元|英镑|日元)"
        ),
    ),
    (
        "date",
        re.compile(
            r"\b\d{4}-\d{1,2}-\d{1,2}\b"
            r"|\b\d{4}/\d{1,2}/\d{1,2}\b"
            rf"|\b{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}\b"
            rf"|\b\d{{1,2}}\s+{_MONTH}\s+\d{{4}}\b"
            r"|\d{4}\s?年(?:\s?\d{1,2}\s?月(?:\s?\d{1,2}\s?日)?)?"
            r"|\bQ[1-4]\s?\d{4}\b|\b\d{4}\s?Q[1-4]\b"
        ),
    ),
    (
        "quantity",
        re.compile(
            rf"(?<![\w.])(?:{_NUM})\s?"
            r"(?:(?:tokens?|[KMGT]i?B|bytes?|ms|s|sec|seconds?|minutes?|min|hours?|h|days?"
            r"|weeks?|months?|years?|px|em|rem|km|kg|g|mg|mm|cm|m|GHz|MHz|Hz|fps|rps|qps"
            r"|req/s|users?|seats?|requests?|calls?|pages?)\b|x(?![A-Za-z0-9])|×)"
            rf"|(?:{_NUM}|{_ZH_NUM})\s?(?:倍|个|次|天|小时|分钟|秒|年|月|周|人|家|项|条|页|款|种)"
        ),
    ),
    (
        "number",
        re.compile(r"(?<![\w.,])\d[\d,]*(?:\.\d+)?(?![\w])"),
    ),
]


def count_fact_signals(text: str) -> dict[str, int]:
    """Count non-overlapping fact signals per category.

    Each category runs on the text left after earlier categories have consumed
    their matches; standalone numbers need at least 2 digits.
    """
    counts: dict[str, int] = {}
    remaining = text
    for name, pattern in FACT_PATTERNS:
        n = 0

        def _sub(m: re.Match[str], name: str = name) -> str:
            nonlocal n
            if name == "number" and sum(ch.isdigit() for ch in m.group(0)) < 2:
                return m.group(0)
            n += 1
            return " " * len(m.group(0))

        remaining = pattern.sub(_sub, remaining)
        counts[name] = n
    return counts
