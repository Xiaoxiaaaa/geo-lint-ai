"""Configuration models and resolution.

Precedence (RFC-0001 section 7.1): CLI > config file > profile > built-in defaults.
v0.1 resolves profile + CLI overrides; reading `.geolint.toml` arrives in v0.2,
but the models below already reject unknown keys so the file format is fixed.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from geolint_ai.errors import ConfigError
from geolint_ai.profiles import DEFAULT_PROFILE, PROFILES

FailOn = Literal["error", "warning", "info", "never"]
SeverityName = Literal["error", "warning", "info"]

DEFAULT_SEARCH_BOTS = [
    "OAI-SearchBot",
    "ChatGPT-User",
    "Claude-SearchBot",
    "Claude-User",
    "PerplexityBot",
    "Perplexity-User",
]
DEFAULT_SEARCH_ENGINES = ["Googlebot", "Bingbot"]
DEFAULT_TRAINING_BOTS = [
    "GPTBot",
    "ClaudeBot",
    "Google-Extended",
    "Applebot-Extended",
    "CCBot",
    "Meta-ExternalAgent",
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ChunkingConfig(_Strict):
    size: int = Field(default=512, gt=0)
    overlap: int = Field(default=50, ge=0)
    strategy: Literal["fixed", "markdown"] = "fixed"
    source: Literal["main", "body"] = "main"
    main_fallback_ratio: float = Field(default=0.30, ge=0, le=1)

    @model_validator(mode="after")
    def _overlap_below_size(self) -> ChunkingConfig:
        if self.overlap >= self.size:
            raise ValueError(
                f"chunk overlap ({self.overlap}) must be smaller than chunk size ({self.size})"
            )
        return self


class Thresholds(_Strict):
    max_js_loss_rate: float = 0.30
    min_snr: float = 0.25
    min_table_retention: float = 0.85
    max_split_rate: float = 0.0
    max_orphan_rate: float = 0.20
    min_rag_integrity: float = 0.80
    min_fact_density: float = 0.5
    csr_min_tokens: int = 50
    csr_script_ratio: float = 0.7


class HeadingConfig(_Strict):
    allow_multiple_h1: bool = True
    first_heading_must_be_h1: bool = False


class OrphanConfig(_Strict):
    extra_pronouns: list[str] = Field(default_factory=list)


class RulesConfig(_Strict):
    ignore: list[str] = Field(default_factory=list)
    select: list[str] = Field(default_factory=list)
    severity: dict[str, SeverityName] = Field(default_factory=dict)
    heading: HeadingConfig = Field(default_factory=HeadingConfig)
    orphan: OrphanConfig = Field(default_factory=OrphanConfig)


class PreflightConfig(_Strict):
    site_url: str | None = None
    site_root: str | None = None
    search_bots: list[str] = Field(default_factory=lambda: list(DEFAULT_SEARCH_BOTS))
    search_engines: list[str] = Field(default_factory=lambda: list(DEFAULT_SEARCH_ENGINES))
    training_bots: list[str] = Field(default_factory=lambda: list(DEFAULT_TRAINING_BOTS))


class HttpConfig(_Strict):
    timeout: float = Field(default=15.0, gt=0)
    connect_timeout: float = Field(default=5.0, gt=0)
    max_redirects: int = Field(default=5, ge=0)
    max_body_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    user_agent: str | None = None


class ResolvedConfig(_Strict):
    """The complete effective configuration; embedded in every JSON report."""

    profile: str = DEFAULT_PROFILE
    encoding: Literal["o200k_base", "cl100k_base"] = "o200k_base"
    fail_on: FailOn = "error"
    escalate_warnings: bool = False
    chunking: ChunkingConfig = Field(default_factory=ChunkingConfig)
    thresholds: Thresholds = Field(default_factory=Thresholds)
    rules: RulesConfig = Field(default_factory=RulesConfig)
    preflight: PreflightConfig = Field(default_factory=PreflightConfig)
    http: HttpConfig = Field(default_factory=HttpConfig)


def _deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def resolve_config(
    profile: str | None = None, overrides: dict[str, Any] | None = None
) -> ResolvedConfig:
    """Build the effective config from a profile plus explicit overrides.

    `overrides` uses the same nested shape as ResolvedConfig (and as the future
    `.geolint.toml`), e.g. ``{"chunking": {"size": 1024}}``.
    """
    name = profile or DEFAULT_PROFILE
    if name not in PROFILES:
        known = ", ".join(sorted(PROFILES))
        raise ConfigError(f"unknown profile {name!r} (known: {known})")
    data: dict[str, Any] = {"profile": name}
    data = _deep_merge(data, PROFILES[name])
    data = _deep_merge(data, overrides or {})
    try:
        return ResolvedConfig.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(_format_validation_error(exc)) from None


def _format_validation_error(exc: ValidationError) -> str:
    lines = ["invalid configuration:"]
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"]) or "<root>"
        lines.append(f"  {loc}: {err['msg']}")
    return "\n".join(lines)
