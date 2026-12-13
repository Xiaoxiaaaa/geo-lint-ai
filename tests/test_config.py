from pathlib import Path

import pytest

from geolint_ai import config_file
from geolint_ai.cli import build_config
from geolint_ai.config import resolve_config
from geolint_ai.errors import ConfigError


def _build(**kw):
    base = dict(
        profile=None,
        config_path=None,
        encoding=None,
        fail_on=None,
        chunk_size=None,
        chunk_overlap=None,
        ignore=[],
        select=[],
        site_url=None,
        site_root=None,
        user_agent=None,
    )
    base.update(kw)
    return build_config(**base)


def test_profiles():
    assert resolve_config().chunking.size == 512
    lc = resolve_config("long-context")
    assert (lc.chunking.size, lc.chunking.overlap, lc.thresholds.min_snr) == (2048, 200, 0.30)
    strict = resolve_config("strict")
    assert strict.escalate_warnings and strict.thresholds.min_table_retention == 1.0
    with pytest.raises(ConfigError, match="unknown profile"):
        resolve_config("nope")


def test_unknown_keys_are_rejected():
    with pytest.raises(ConfigError, match=r"thresholds\.min_snrr"):
        resolve_config(overrides={"thresholds": {"min_snrr": 1}})


def test_overlap_must_be_below_size():
    with pytest.raises(ConfigError, match="overlap"):
        resolve_config(overrides={"chunking": {"size": 100, "overlap": 100}})


def test_config_file_and_cli_precedence(tmp_path: Path, monkeypatch):
    (tmp_path / ".geolint.toml").write_text(
        """
[geolint]
profile = "long-context"
fail_on = "warning"

[thresholds]
min_snr = 0.5

[rules]
ignore = ["missing-llms-txt"]

[rules.severity]
"low-snr" = "error"
"""
    )
    sub = tmp_path / "site" / "dist"
    sub.mkdir(parents=True)
    monkeypatch.chdir(sub)  # found by walking upwards
    cfg = _build()
    assert cfg.profile == "long-context" and cfg.chunking.size == 2048
    assert cfg.thresholds.min_snr == 0.5  # file beats profile
    assert cfg.fail_on == "warning"
    assert cfg.rules.ignore == ["I001"] and cfg.rules.severity == {"W002": "error"}
    cfg = _build(profile="strict", chunk_size=1024, ignore=["W006"], fail_on="error")
    assert cfg.profile == "strict" and cfg.chunking.size == 1024
    assert cfg.thresholds.min_snr == 0.5
    assert cfg.rules.ignore == ["I001", "W006"] and cfg.fail_on == "error"


def test_pyproject_tool_section(tmp_path: Path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text('[tool.geolint]\nprofile = "strict"\n')
    monkeypatch.chdir(tmp_path)
    assert _build().profile == "strict"


def test_later_sections_and_unknown_rules(tmp_path: Path):
    p = tmp_path / ".geolint.toml"
    p.write_text("[diff]\nmin_delta = 0.1\n")
    with pytest.raises(ConfigError, match=r"v0\.2"):
        config_file.load(p)
    p.write_text("[rules]\nignore = ['W999']\n")
    with pytest.raises(ConfigError, match="W999"):
        _build(config_path=p)
    p.write_text("[bogus]\nx = 1\n")
    with pytest.raises(ConfigError, match="bogus"):
        config_file.load(p)


def test_example_config_is_valid():
    path = Path(__file__).resolve().parent.parent / "docs" / "geolint.example.toml"
    cfg = _build(config_path=path)
    assert cfg.rules.ignore == ["I001"]
    assert cfg.rules.severity == {"W002": "info", "W004": "error"}
