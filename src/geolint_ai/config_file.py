"""Read `.geolint.toml` or `[tool.geolint]` in pyproject.toml (RFC-0001 section 7)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from geolint_ai.errors import ConfigError

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

_SECTIONS = {"chunking", "thresholds", "rules", "preflight", "http"}
_TOP_LEVEL = {"profile", "encoding", "fail_on"}
_LATER = {"diff": "0.2", "overrides": "0.2", "sarif": "0.3"}


def find_config(start: Path) -> Path | None:
    """First `.geolint.toml`, or pyproject.toml with [tool.geolint], walking upwards."""
    for directory in [start, *start.parents]:
        candidate = directory / ".geolint.toml"
        if candidate.is_file():
            return candidate
        pyproject = directory / "pyproject.toml"
        if pyproject.is_file():
            try:
                data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            except (OSError, tomllib.TOMLDecodeError):
                continue
            if "geolint" in data.get("tool", {}):
                return pyproject
    return None


def load(path: Path) -> dict[str, Any]:
    """Return config overrides in ResolvedConfig's nested shape."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"config file not found: {path}") from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: invalid TOML: {exc}") from None
    if path.name == "pyproject.toml":
        data = data.get("tool", {}).get("geolint", {})
        # In pyproject everything lives under [tool.geolint]; allow both
        # [tool.geolint] profile = ... and [tool.geolint.geolint] profile = ...
    out: dict[str, Any] = {}
    for key, value in data.items():
        if key == "geolint":
            if not isinstance(value, dict):
                raise ConfigError(f"{path}: [geolint] must be a table")
            for k, v in value.items():
                if k not in _TOP_LEVEL:
                    raise ConfigError(f"{path}: unknown key geolint.{k}")
                out[k] = v
        elif key in _TOP_LEVEL or key in _SECTIONS:
            out[key] = value
        elif key in _LATER:
            raise ConfigError(f"{path}: [{key}] is not supported until v{_LATER[key]}")
        else:
            raise ConfigError(f"{path}: unknown section or key {key!r}")
    return out
