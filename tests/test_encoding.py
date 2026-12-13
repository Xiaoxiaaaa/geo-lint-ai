import hashlib

import pytest

from geolint_ai.core import tokens

SAMPLES = [
    "Hello, world!",
    "中文分词测试：生成式引擎优化。",
    "def f(x):\n    return x ** 2  # 🎉",
    "| Plan | Price |\n|---|---|\n| Pro | $29 |",
    "é́ \U0001f469‍\U0001f4bb \t\n\n  ",
]


def test_bundled_file_hash_if_present():
    path = tokens.BUNDLED_DIR / "o200k_base.tiktoken"
    if not path.exists():
        pytest.skip("o200k_base.tiktoken not bundled yet (run scripts/build_encoding.py)")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == tokens.ENCODINGS["o200k_base"]["sha256"]


def test_tokenizer_roundtrip():
    tok = tokens.Tokenizer("o200k_base")
    for s in SAMPLES:
        assert tok.decode(tok.encode(s)) == s
    assert tok.count("") == 0
    # special tokens are treated as text, never raise
    assert tok.count("<|endoftext|>") > 1


def test_local_file_matches_tiktoken_constructor():
    files = [p for p in tokens.candidate_files("o200k_base") if p.is_file()]
    if not files:
        pytest.skip("no local o200k_base file")
    import tiktoken

    data = files[0].read_bytes()
    enc = tiktoken.Encoding(
        name="o200k_ref",
        pat_str=tokens.ENCODINGS["o200k_base"]["pat_str"],
        mergeable_ranks=tokens._parse_bpe(data),
        special_tokens=tokens.ENCODINGS["o200k_base"]["special_tokens"],
    )
    ours = tokens.get_encoding("o200k_base")
    for s in SAMPLES:
        assert ours.encode(s, disallowed_special=()) == enc.encode(s, disallowed_special=())


@pytest.mark.network
def test_matches_official_tiktoken():
    import tiktoken

    official = tiktoken.get_encoding("o200k_base")
    ours = tokens.Tokenizer("o200k_base")
    for s in SAMPLES:
        assert ours.encode(s) == official.encode(s, disallowed_special=())


def test_hash_mismatch_is_reported(tmp_path, monkeypatch):
    bad = tmp_path / "geo-lint" / "tiktoken"
    bad.mkdir(parents=True)
    (bad / "cl100k_base.tiktoken").write_bytes(b"not a bpe file")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    tokens.get_encoding.cache_clear()
    try:
        with pytest.raises(tokens.EncodingUnavailable, match="SHA-256"):
            tokens.get_encoding("cl100k_base")
    finally:
        tokens.get_encoding.cache_clear()
