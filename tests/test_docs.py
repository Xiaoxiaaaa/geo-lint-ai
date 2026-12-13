import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_rules_doc_is_up_to_date():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        from gen_rules_doc import OUT, render
    finally:
        sys.path.pop(0)
    assert OUT.read_text(encoding="utf-8") == render(), "run scripts/gen_rules_doc.py"


def test_help_urls_point_at_rules_doc_anchors():
    from geolint_ai.rules import all_rules

    doc = (ROOT / "docs" / "rules.md").read_text(encoding="utf-8")
    for r in all_rules():
        assert r.help_url.endswith(f"docs/rules.md#{r.id.lower()}-{r.name}")
        assert f"## {r.id} {r.name}" in doc
