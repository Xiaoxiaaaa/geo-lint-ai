"""JSON output (RFC-0001 section 9.1). Byte-identical for identical inputs."""

from __future__ import annotations

import json
from typing import Any

from geolint_ai.models import Report


def to_dict(report: Report) -> dict[str, Any]:
    data = report.model_dump(mode="json")
    for t in data["targets"]:
        if t.get("elapsed_ms") is None:
            t.pop("elapsed_ms", None)
        fetch = t.get("fetch")
        if fetch is not None and fetch.get("elapsed_ms") is None:
            del fetch["elapsed_ms"]
    return data


def render(report: Report) -> str:
    return json.dumps(to_dict(report), indent=2, ensure_ascii=False) + "\n"


def schema() -> str:
    return json.dumps(Report.model_json_schema(), indent=2, ensure_ascii=False) + "\n"
