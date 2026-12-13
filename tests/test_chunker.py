import itertools

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from geolint_ai.core.chunker import chunk, chunk_fixed, chunk_markdown
from geolint_ai.core.tokens import Tokenizer

TOK = Tokenizer("o200k_base")


def test_fixed_window_offsets():
    text = "word " * 1200
    chunks = chunk_fixed(text, TOK, 512, 50)
    assert [c.token_start for c in chunks[:3]] == [0, 462, 924]
    assert all(c.token_end - c.token_start == 512 for c in chunks[:-1])
    assert chunks[-1].token_end == len(TOK.encode(text))


def test_empty_text_gives_one_empty_chunk():
    chunks = chunk_fixed("", TOK, 512, 50)
    assert len(chunks) == 1 and chunks[0].text == ""


def test_invalid_overlap():
    with pytest.raises(ValueError):
        chunk_fixed("x", TOK, 10, 10)


def test_markdown_strategy_keeps_heading_path():
    text = "# A\n" + "alpha " * 30 + "\n## B\n" + "beta " * 30 + "\n```\n# not a heading\n```\n"
    chunks = chunk_markdown(text, TOK, 16, 4)
    paths = {c.heading_path for c in chunks}
    assert ("A",) in paths and ("A", "B") in paths
    assert all("# not a heading" not in "".join(c.heading_path) for c in chunks)
    starts = [c.token_start for c in chunks]
    assert starts == sorted(starts)


@settings(max_examples=60, deadline=None)
@given(
    text=st.text(
        alphabet=st.sampled_from(list("abc xyz|#-`\n中文。.!?")), min_size=0, max_size=600
    ),
    size=st.integers(min_value=2, max_value=64),
    data=st.data(),
)
def test_fixed_chunker_invariants(text, size, data):
    overlap = data.draw(st.integers(min_value=0, max_value=size - 1))
    ids = TOK.encode(text)
    chunks = chunk(text, TOK, size, overlap, "fixed")
    # chunks cover every token
    covered = set()
    for c in chunks:
        covered.update(range(c.token_start, c.token_end))
    assert covered == set(range(len(ids)))
    # adjacent full windows overlap by exactly `overlap`
    for a, b in itertools.pairwise(chunks):
        assert a.token_end - b.token_start == overlap
    assert [c.index for c in chunks] == list(range(len(chunks)))
