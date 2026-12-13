"""E002 robots-block-search, I003 robots-block-training, I001 missing-llms-txt.

The allow/deny decision always comes from `protego`. Because protego does not
say *which* line matched, `locate_rule` re-parses robots.txt only to point the
user at the responsible User-agent group and Allow/Disallow line (RFC 5.1.1).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from geolint_ai.core.context import AnalysisContext
from geolint_ai.core.inputs import TextResource
from geolint_ai.models import Diagnostic, Severity
from geolint_ai.rules.base import Capability, Rule, SkipRule, register


@dataclass
class _Group:
    agents: list[tuple[int, str]] = field(default_factory=list)
    rules: list[tuple[int, str, str]] = field(default_factory=list)  # (line, kind, path)


def _parse_groups(text: str) -> list[_Group]:
    groups: list[_Group] = []
    current: _Group | None = None
    last_was_agent = False
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if current is None or not last_was_agent:
                current = _Group()
                groups.append(current)
            current.agents.append((lineno, value))
            last_was_agent = True
        elif key in ("allow", "disallow") and current is not None:
            current.rules.append((lineno, key, value))
            last_was_agent = False
        else:
            last_was_agent = False
    return groups


def _pattern_regex(path: str) -> re.Pattern[str]:
    anchored = path.endswith("$")
    body = re.escape(path[:-1] if anchored else path).replace(r"\*", ".*")
    return re.compile("^" + body + ("$" if anchored else ""))


def _agent_matches(agent: str, bot: str) -> bool:
    return agent.lower() == bot.lower()


def locate_rule(text: str, bot: str, path: str) -> dict[str, Any] | None:
    """Find the group and the longest matching rule line that applies to `bot` at `path`."""
    groups = _parse_groups(text)
    matching = [g for g in groups if any(_agent_matches(a, bot) for _, a in g.agents)]
    if not matching:
        matching = [g for g in groups if any(a == "*" for _, a in g.agents)]
    if not matching:
        return None
    best: tuple[int, str, str] | None = None
    best_len = -1
    for g in matching:
        for lineno, kind, rpath in g.rules:
            if not rpath:
                continue
            if _pattern_regex(rpath).match(path):
                length = len(rpath)
                # Longest match wins; on a tie Allow wins (RFC 9309 2.2.2).
                if length > best_len or (
                    length == best_len and kind == "allow" and best and best[1] == "disallow"
                ):
                    best, best_len = (lineno, kind, rpath), length
    group = matching[0]
    result: dict[str, Any] = {
        "group_line": group.agents[0][0],
        "user_agents": [a for _, a in group.agents],
    }
    if best is not None:
        lineno, kind, rpath = best
        result.update({"line": lineno, "rule": f"{kind.capitalize()}: {rpath}"})
    return result


def robots_unreachable(res: TextResource) -> bool:
    return res.status is None or res.status >= 500


def _check_paths(ctx: AnalysisContext) -> list[str]:
    target = ctx.fetch.site_path or "/"
    return [target] if target == "/" else [target, "/"]


def blocked_bots(ctx: AnalysisContext, bots: list[str]) -> list[dict[str, Any]]:
    """Bots from `bots` that may not fetch the target path or "/"."""
    assert ctx.preflight is not None
    res = ctx.preflight.robots
    if res.status is not None and 400 <= res.status < 500:
        return []  # RFC 9309: unavailable robots.txt means allow all
    from protego import Protego

    parser = Protego.parse(res.text)
    out = []
    for bot in bots:
        paths = [p for p in _check_paths(ctx) if not parser.can_fetch(p, bot)]
        if paths:
            entry: dict[str, Any] = {"bot": bot, "blocked_paths": paths}
            located = locate_rule(res.text, bot, paths[0])
            if located:
                entry.update(located)
            out.append(entry)
    return out


@register
class RobotsBlockSearch(Rule):
    id = "E002"
    name = "robots-block-search"
    default_severity = Severity.ERROR
    needs = frozenset({Capability.SITE})
    content = False
    summary = "robots.txt blocks an AI search / retrieval crawler or a search engine."
    explain = (
        "For each bot in [preflight] search_bots and search_engines, checks the target "
        "path and '/' with protego. A robots.txt that answers 4xx allows everything; "
        "5xx or unreachable means everything is disallowed (RFC 9309)."
    )
    fix = (
        "Add an explicit group for search crawlers, e.g. 'User-agent: OAI-SearchBot' "
        "followed by 'Allow: /'. Blocking training-only crawlers (GPTBot, CCBot, ...) "
        "is a separate choice; see I003."
    )

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:
        assert ctx.preflight is not None
        cfg = ctx.config.preflight
        res = ctx.preflight.robots
        if robots_unreachable(res):
            why = f"HTTP {res.status}" if res.status is not None else (res.error or "unreachable")
            affected = [*cfg.search_bots, *cfg.search_engines]
            if not affected:
                return []
            return [
                self.diag(
                    f"robots.txt is unreachable ({why}); crawlers must treat the whole site "
                    "as disallowed (RFC 9309). This may be temporary, so retry before acting",
                    evidence={"robots_url": res.url, "status": res.status, "bots": affected},
                )
            ]
        out = []
        for entry in blocked_bots(ctx, cfg.search_bots):
            out.append(
                self.diag(
                    f"robots.txt blocks AI search crawler {entry['bot']} from "
                    f"{entry['blocked_paths'][0]}; the page cannot appear in its AI search answers",
                    evidence={"robots_url": res.url, **entry},
                )
            )
        for entry in blocked_bots(ctx, cfg.search_engines):
            out.append(
                self.diag(
                    f"robots.txt blocks search engine {entry['bot']} from "
                    f"{entry['blocked_paths'][0]}; this affects classic search and AI answers "
                    "built on it (Google AI Overviews, Microsoft Copilot)",
                    evidence={"robots_url": res.url, "group": "search_engines", **entry},
                )
            )
        return out


@register
class RobotsBlockTraining(Rule):
    id = "I003"
    name = "robots-block-training"
    default_severity = Severity.INFO
    needs = frozenset({Capability.SITE})
    content = False
    summary = "robots.txt blocks model-training crawlers (informational)."
    explain = (
        "Same check as E002 for [preflight] training_bots. Blocking training is a "
        "legitimate choice; this is a reminder that some vendors share configuration "
        "between their training and retrieval crawlers."
    )
    fix = "No action needed if intentional. Make sure search crawlers are still allowed (E002)."

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:
        assert ctx.preflight is not None
        if robots_unreachable(ctx.preflight.robots):
            raise SkipRule("robots.txt unreachable (reported by E002)")
        entries = blocked_bots(ctx, ctx.config.preflight.training_bots)
        if not entries:
            return []
        names = ", ".join(e["bot"] for e in entries)
        return [
            self.diag(
                f"robots.txt blocks training crawlers: {names}",
                evidence={"robots_url": ctx.preflight.robots.url, "bots": entries},
            )
        ]


_MD_LINK = re.compile(r"\[[^\]\n]+\]\([^)\s]+[^)]*\)")


def llms_txt_problem(res: TextResource) -> str | None:
    if res.status != 200:
        return "missing" if res.status is not None else f"unreachable ({res.error})"
    head = res.text[:2048].lower()
    if "<html" in head or "<!doctype" in head:
        return "invalid: response is HTML (probably an SPA fallback route)"
    first = next((ln for ln in res.text.splitlines() if ln.strip()), "")
    if not first.startswith("# "):
        return "invalid: first line is not an H1 ('# Project name')"
    if not _MD_LINK.search(res.text):
        return "invalid: no Markdown links ('[title](url)')"
    return None


@register
class MissingLlmsTxt(Rule):
    id = "I001"
    name = "missing-llms-txt"
    default_severity = Severity.INFO
    needs = frozenset({Capability.SITE})
    content = False
    summary = "The site has no valid /llms.txt."
    explain = (
        "Fetches <origin>/llms.txt and checks: HTTP 200, not HTML, first non-empty line "
        "is an H1, and at least one Markdown link (llmstxt.org)."
    )
    fix = "Serve a Markdown /llms.txt at the site root that follows llmstxt.org."

    def check(self, ctx: AnalysisContext) -> Iterable[Diagnostic]:
        assert ctx.preflight is not None
        res = ctx.preflight.llms
        problem = llms_txt_problem(res)
        if problem is None:
            return []
        return [
            self.diag(
                f"llms.txt {problem}",
                evidence={"llms_url": res.url, "status": res.status, "problem": problem},
            )
        ]
