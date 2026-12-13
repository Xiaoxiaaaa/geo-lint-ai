"""Built-in profiles (RFC-0001 section 7.2)."""

from __future__ import annotations

from typing import Any

DEFAULT_PROFILE = "rag-512"

PROFILES: dict[str, dict[str, Any]] = {
    "rag-512": {
        "chunking": {"size": 512, "overlap": 50},
        "thresholds": {
            "max_js_loss_rate": 0.30,
            "min_snr": 0.25,
            "min_table_retention": 0.85,
            "max_split_rate": 0.0,
            "max_orphan_rate": 0.20,
            "min_rag_integrity": 0.80,
        },
        "escalate_warnings": False,
    },
    "long-context": {
        "chunking": {"size": 2048, "overlap": 200},
        "thresholds": {
            "max_js_loss_rate": 0.30,
            "min_snr": 0.30,
            "min_table_retention": 0.85,
            "max_split_rate": 0.0,
            "max_orphan_rate": 0.30,
            "min_rag_integrity": 0.75,
        },
        "escalate_warnings": False,
    },
    "strict": {
        "chunking": {"size": 512, "overlap": 50},
        "thresholds": {
            "max_js_loss_rate": 0.10,
            "min_snr": 0.35,
            "min_table_retention": 1.00,
            "max_split_rate": 0.0,
            "max_orphan_rate": 0.10,
            "min_rag_integrity": 0.90,
        },
        "escalate_warnings": True,
    },
}
