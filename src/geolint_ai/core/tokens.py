"""tiktoken wrapper (RFC-0001 sections 11, 12.3, decision D7).

Lookup order for an encoding's BPE file:

1. bundled with the wheel: ``geolint_ai/data/tiktoken/<name>.tiktoken``
2. the geo-lint cache filled by ``geo-lint setup``
3. ``tiktoken.get_encoding`` (downloads on first use)

For 1 and 2 the Encoding is constructed directly from the file, so we never
touch ``TIKTOKEN_CACHE_DIR`` or tiktoken's download cache. Files are checked
against the SHA-256 that tiktoken itself pins.
"""

from __future__ import annotations

import base64
import hashlib
import os
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

from geolint_ai.errors import EncodingUnavailable

if TYPE_CHECKING:
    import tiktoken

# Copied from tiktoken_ext/openai_public.py (MIT licence, (c) OpenAI).
_O200K_PAT = "|".join(
    [
        r"""[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]*[\p{Ll}\p{Lm}\p{Lo}\p{M}]+(?i:'s|'t|'re|'ve|'m|'ll|'d)?""",
        r"""[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]+[\p{Ll}\p{Lm}\p{Lo}\p{M}]*(?i:'s|'t|'re|'ve|'m|'ll|'d)?""",
        r"""\p{N}{1,3}""",
        r""" ?[^\s\p{L}\p{N}]+[\r\n/]*""",
        r"""\s*[\r\n]+""",
        r"""\s+(?!\S)""",
        r"""\s+""",
    ]
)
_CL100K_PAT = (
    r"""'(?i:[sdmt]|ll|ve|re)|[^\r\n\p{L}\p{N}]?+\p{L}++|\p{N}{1,3}+| ?[^\s\p{L}\p{N}]++[\r\n]*+"""
    r"""|\s++$|\s*[\r\n]|\s+(?!\S)|\s"""
)

ENCODINGS: dict[str, dict] = {
    "o200k_base": {
        "url": "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken",
        "sha256": "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
        "pat_str": _O200K_PAT,
        "special_tokens": {"<|endoftext|>": 199999, "<|endofprompt|>": 200018},
    },
    "cl100k_base": {
        "url": "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken",
        "sha256": "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
        "pat_str": _CL100K_PAT,
        "special_tokens": {
            "<|endoftext|>": 100257,
            "<|fim_prefix|>": 100258,
            "<|fim_middle|>": 100259,
            "<|fim_suffix|>": 100260,
            "<|endofprompt|>": 100276,
        },
    },
}

BUNDLED_DIR = Path(__file__).resolve().parent.parent / "data" / "tiktoken"


def cache_dir() -> Path:
    """Where `geo-lint setup` stores encodings ($XDG_CACHE_HOME/geo-lint/tiktoken)."""
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(base) / "geo-lint" / "tiktoken"


def candidate_files(name: str) -> list[Path]:
    return [BUNDLED_DIR / f"{name}.tiktoken", cache_dir() / f"{name}.tiktoken"]


def sha256_ok(data: bytes, name: str) -> bool:
    return hashlib.sha256(data).hexdigest() == ENCODINGS[name]["sha256"]


def _parse_bpe(data: bytes) -> dict[bytes, int]:
    ranks: dict[bytes, int] = {}
    for line in data.splitlines():
        if not line:
            continue
        token, rank = line.split()
        ranks[base64.b64decode(token)] = int(rank)
    return ranks


@cache
def get_encoding(name: str) -> tiktoken.Encoding:
    import tiktoken

    if name not in ENCODINGS:
        raise EncodingUnavailable(f"unsupported encoding {name!r}")
    spec = ENCODINGS[name]
    for path in candidate_files(name):
        if not path.is_file():
            continue
        data = path.read_bytes()
        if not sha256_ok(data, name):
            raise EncodingUnavailable(
                f"{path} does not match the expected SHA-256 for {name}; delete it and "
                f"run `geo-lint setup --encoding {name}`"
            )
        return tiktoken.Encoding(
            name=name,
            pat_str=spec["pat_str"],
            mergeable_ranks=_parse_bpe(data),
            special_tokens=spec["special_tokens"],
        )
    try:
        return tiktoken.get_encoding(name)
    except Exception as exc:  # network errors surface as many types
        raise EncodingUnavailable(
            f"tiktoken encoding {name!r} is not available offline and could not be "
            f"downloaded ({type(exc).__name__}). Run `geo-lint setup --encoding {name}` "
            "on a machine with network access."
        ) from None


class Tokenizer:
    """Small facade so the rest of the core never imports tiktoken directly."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._enc = get_encoding(name)

    def encode(self, text: str) -> list[int]:
        return self._enc.encode(text, disallowed_special=())

    def decode(self, ids: list[int]) -> str:
        return self._enc.decode(ids, errors="replace")

    def count(self, text: str) -> int:
        return len(self.encode(text)) if text else 0
