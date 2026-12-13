import json
from pathlib import Path

import pytest
from conftest import FIXTURES

from geolint_ai.config import resolve_config
from geolint_ai.reporters import json_rep
from geolint_ai.runner import Runner

HTML_FIXTURES = sorted(p.name for p in FIXTURES.glob("*.html"))
SNAPSHOTS = Path(__file__).parent / "snapshots"


def _report_json(name: str) -> str:
    report = Runner(resolve_config()).run([str(FIXTURES / name)])
    return json_rep.render(report)


@pytest.mark.parametrize("name", HTML_FIXTURES)
def test_output_is_byte_identical_across_runs(name):
    outputs = {_report_json(name) for _ in range(5)}
    assert len(outputs) == 1


@pytest.mark.parametrize("name", HTML_FIXTURES)
def test_snapshot(name, request):
    data = json.loads(_report_json(name))
    target = data["targets"][0]
    target["target"] = name  # path-independent
    current = json.dumps(target, indent=2, ensure_ascii=False) + "\n"
    snap = SNAPSHOTS / f"{Path(name).stem}.json"
    if request.config.getoption("--update-snapshots") or not snap.exists():
        SNAPSHOTS.mkdir(exist_ok=True)
        snap.write_text(current, encoding="utf-8")
        if not request.config.getoption("--update-snapshots"):
            pytest.fail(f"snapshot {snap.name} was missing and has been written; re-run")
    assert current == snap.read_text(encoding="utf-8"), (
        f"report for {name} changed; review and run pytest --update-snapshots"
    )
