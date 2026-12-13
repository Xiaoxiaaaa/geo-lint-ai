"""Rule protocol, registry and capabilities (RFC-0001 section 6.4)."""

from __future__ import annotations

import enum
from collections.abc import Iterable
from typing import Any, ClassVar

from geolint_ai.core.context import AnalysisContext
from geolint_ai.models import Diagnostic, Location, Severity

HELP_BASE = "https://github.com/Xiaoxiaaaa/geo-lint-ai/blob/main/docs/rules.md"


class Capability(enum.Enum):
    SITE = "site"  # robots.txt / llms.txt available (URL mode or --site-url)
    HTTP = "http"  # page was fetched over HTTP
    RENDER = "render"  # --render (v0.2)


CAPABILITY_HINT = {
    Capability.SITE: "requires a URL target or --site-url",
    Capability.HTTP: "requires a URL target",
    Capability.RENDER: "requires --render",
}


class SkipRule(Exception):
    """Raised from check() when the rule does not apply to this page."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Rule:
    id: ClassVar[str]
    name: ClassVar[str]
    default_severity: ClassVar[Severity]
    needs: ClassVar[frozenset[Capability]] = frozenset()
    content: ClassVar[bool] = True  # skipped when the fetch was blocked
    since: ClassVar[str] = "0.1"
    summary: ClassVar[str] = ""
    explain: ClassVar[str] = ""  # formula / logic
    fix: ClassVar[str] = ""

    @property
    def help_url(self) -> str:
        return f"{HELP_BASE}#{self.id.lower()}-{self.name}"

    @property
    def implemented(self) -> bool:
        return True

    def diag(
        self,
        message: str,
        *,
        metric: float | None = None,
        threshold: float | None = None,
        location: Location | None = None,
        evidence: dict[str, Any] | None = None,
    ) -> Diagnostic:
        return Diagnostic(
            rule_id=self.id,
            rule_name=self.name,
            severity=self.default_severity,
            message=message,
            metric=None if metric is None else round(metric, 4),
            threshold=threshold,
            location=location,
            evidence=evidence or {},
            help_url=self.help_url,
        )

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:
        raise NotImplementedError


REGISTRY: dict[str, Rule] = {}


def register(cls: type[Rule]) -> type[Rule]:
    rule = cls()
    if rule.id in REGISTRY:
        raise RuntimeError(f"duplicate rule id {rule.id}")
    REGISTRY[rule.id] = rule
    return cls


def all_rules() -> list[Rule]:
    _load_builtin_rules()
    return [REGISTRY[k] for k in sorted(REGISTRY, key=_rule_order)]


def _rule_order(rule_id: str) -> tuple[int, str]:
    return ({"E": 0, "W": 1, "I": 2}.get(rule_id[0], 3), rule_id)


def resolve_rule_ref(ref: str) -> str | None:
    """Map a rule id (case-insensitive) or kebab-case name to its id."""
    _load_builtin_rules()
    ref = ref.strip()
    if ref.upper() in REGISTRY:
        return ref.upper()
    for rule in REGISTRY.values():
        if rule.name == ref.lower():
            return rule.id
    return None


_loaded = False


def _load_builtin_rules() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    from geolint_ai.rules import (  # noqa: F401
        fetch,
        js_loss,
        markdown,
        preflight,
        rag_chunks,
        snr,
    )
