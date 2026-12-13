"""Report data model (RFC-0001 section 6). All models are frozen."""

from __future__ import annotations

import sys
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from geolint_ai.config import ResolvedConfig

if sys.version_info >= (3, 11):
    from enum import StrEnum
else:  # pragma: no cover
    from enum import Enum

    class StrEnum(str, Enum):
        def __str__(self) -> str:
            return str(self.value)


SCHEMA_VERSION = "1"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"

    @property
    def rank(self) -> int:
        """Lower is more severe; used for sorting and --fail-on."""
        return {"error": 0, "warning": 1, "info": 2}[self.value]


class RuleStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    DISABLED = "disabled"


class Location(_Frozen):
    line: int | None = None
    column: int | None = None
    selector: str | None = None
    chunk_index: int | None = None


class Diagnostic(_Frozen):
    rule_id: str
    rule_name: str
    severity: Severity
    message: str
    metric: float | None = None
    threshold: float | None = None
    location: Location | None = None
    evidence: dict[str, Any] = Field(default_factory=dict)
    help_url: str

    def sort_key(self) -> tuple[int, str, int, int]:
        loc = self.location or Location()
        return (
            self.severity.rank,
            self.rule_id,
            loc.line if loc.line is not None else 0,
            loc.chunk_index if loc.chunk_index is not None else -1,
        )


class FetchMeta(_Frozen):
    kind: str  # "http" | "file" | "stdin"
    status: int | None = None
    bytes: int = 0
    content_type: str | None = None
    truncated: bool = False
    elapsed_ms: int | None = None  # only with --timing


class Metrics(_Frozen):
    tokens_main: int = 0
    tokens_all_visible: int = 0
    tokens_rendered: int | None = None
    js_loss_rate: float | None = None
    snr: float | None = None
    fact_density: float | None = None
    table_expected: int = 0
    table_retained: int = 0
    table_retention: float | None = None
    heading_outline: list[tuple[int, str]] = Field(default_factory=list)
    chunk_source: str | None = None
    chunk_source_reason: str | None = None
    chunk_count: int = 0
    rag_split_rate: float | None = None
    rag_orphan_rate: float | None = None
    rag_integrity: float | None = None
    jsonld_types_raw: list[str] = Field(default_factory=list)
    jsonld_types_rendered: list[str] | None = None


class TargetReport(_Frozen):
    target: str
    final_url: str | None = None
    error: str | None = None  # runtime error for this target (exit code 2)
    elapsed_ms: int | None = None  # fetch + analysis; only with --timing
    fetch: FetchMeta | None = None
    metrics: Metrics | None = None
    rule_status: dict[str, RuleStatus] = Field(default_factory=dict)
    skip_reasons: dict[str, str] = Field(default_factory=dict)
    diagnostics: list[Diagnostic] = Field(default_factory=list)
    suppressed: list[Diagnostic] = Field(default_factory=list)


class ToolMeta(_Frozen):
    name: str = "geo-lint"
    version: str
    encoding: str
    dependencies: dict[str, str] = Field(default_factory=dict)


class Summary(_Frozen):
    targets: int
    errors: int
    warnings: int
    info: int
    runtime_errors: int
    exit_code: int


class Report(_Frozen):
    schema_version: str = SCHEMA_VERSION
    tool: ToolMeta
    config: ResolvedConfig
    targets: list[TargetReport]
    summary: Summary
