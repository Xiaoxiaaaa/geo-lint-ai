import json

import httpx
import respx
from conftest import FIXTURES

from geolint_ai.cli import main


def run(capsys, *args):
    code = main([*args, "--no-color"] if args and args[0] != "setup" else list(args))
    out = capsys.readouterr()
    return code, out.out, out.err


def f(name):
    return str(FIXTURES / name)


def test_clean_page_exits_0(capsys):
    code, out, _ = run(capsys, f("clean_article.html"))
    assert code == 0 and "0 problems" in out


def test_warnings_pass_by_default_and_fail_with_fail_on(capsys):
    assert run(capsys, f("heading_skip.html"))[0] == 0
    assert run(capsys, f("heading_skip.html"), "--fail-on", "warning")[0] == 1
    assert run(capsys, f("heading_skip.html"), "--fail-on", "never")[0] == 0


def test_strict_profile_escalates_warnings(capsys):
    code, out, _ = run(capsys, f("heading_skip.html"), "--profile", "strict", "-f", "json")
    assert code == 1
    data = json.loads(out)
    assert {d["severity"] for d in data["targets"][0]["diagnostics"]} == {"error"}


def test_info_does_not_escalate_in_strict(capsys):
    code, out, _ = run(capsys, f("clean_article.html"), "-p", "strict", "-f", "json")
    assert code == 0


def test_ignore_and_select(capsys):
    code, out, _ = run(capsys, f("heading_skip.html"), "--ignore", "W004", "-f", "json")
    t = json.loads(out)["targets"][0]
    assert t["rule_status"]["W004"] == "disabled" and not t["diagnostics"]
    code, out, _ = run(capsys, f("heading_skip.html"), "--select", "low-snr,W001", "-f", "json")
    t = json.loads(out)["targets"][0]
    assert {k for k, v in t["rule_status"].items() if v != "disabled"} == {"W001", "W002"}


def test_runtime_errors_exit_2(capsys):
    code, out, _ = run(capsys, f("clean_article.html"), str(FIXTURES / "missing.html"))
    assert code == 2 and "file not found" in out
    assert (
        run(capsys, "--chunk-size", "10", "--chunk-overlap", "10", f("clean_article.html"))[0] == 2
    )
    assert run(capsys, "--ignore", "W999", f("clean_article.html"))[0] == 2
    assert run(capsys)[0] == 2
    assert run(capsys, "-f", "sarif", f("clean_article.html"))[0] == 2


def test_render_without_playwright_exits_2(capsys):
    code, _, err = run(capsys, "--render", f("clean_article.html"))
    assert code == 2 and ("playwright" in err.lower() or "v0.2" in err)


def test_json_output_to_file(capsys, tmp_path):
    out_file = tmp_path / "r.json"
    code, out, _ = run(capsys, f("div_grid_table.html"), "-f", "json", "-o", str(out_file))
    assert code == 0 and out == ""
    data = json.loads(out_file.read_text())
    assert data["schema_version"] == "1"
    assert data["summary"]["warnings"] == 1
    assert "elapsed_ms" not in data["targets"][0]["fetch"]
    assert data["config"]["profile"] == "rag-512"


def test_timing_flag_adds_elapsed(capsys):
    code, out, _ = run(capsys, f("clean_article.html"), "-f", "json", "--timing")
    assert code == 0
    t = json.loads(out)["targets"][0]
    assert isinstance(t["elapsed_ms"], int) and isinstance(t["fetch"]["elapsed_ms"], int)


def test_dumps(capsys):
    _, out, _ = run(capsys, "--dump-md", f("clean_article.html"))
    assert out.startswith("# How we cut p95 latency by 38%")
    _, out, _ = run(capsys, "--dump-text", f("clean_article.html"))
    assert "How we cut p95 latency" in out and "#" not in out.splitlines()[0]
    _, out, _ = run(capsys, "--dump-chunks", f("long_doc_with_code.html"))
    assert out.startswith("═══ chunk #0 · tokens [0..512)")
    assert "flags: split:code" in out
    _, out, _ = run(capsys, "--dump-md", "--md-source", "body", f("high_noise.html"))
    assert "Product category number 1" in out


def test_stdin(capsys, monkeypatch):
    import io
    import sys

    html = (FIXTURES / "heading_skip.html").read_bytes()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(html)))
    code, out, _ = run(capsys, "-", "-f", "json")
    assert json.loads(out)["targets"][0]["target"] == "<stdin>"


def test_list_explain_schema_version(capsys):
    code, out, _ = run(capsys, "--list-rules")
    assert code == 0 and out.count("\n") == 15 and "W003  md-table-collapsed" in out
    code, out, _ = run(capsys, "--explain", "md-table-collapsed")
    assert code == 0 and "TableRetention" in out
    assert run(capsys, "--explain", "nope")[0] == 2
    code, out, _ = run(capsys, "--print-schema")
    assert json.loads(out)["title"] == "Report"
    code, out, _ = run(capsys, "--version")
    assert out.startswith("geo-lint 0.1")


@respx.mock
def test_url_mode_end_to_end(capsys):
    page = (FIXTURES / "clean_article.html").read_text()
    respx.get("https://example.com/blog/p95").mock(return_value=httpx.Response(200, html=page))
    respx.get("https://example.com/robots.txt").mock(
        return_value=httpx.Response(200, text=(FIXTURES / "robots" / "block_all.txt").read_text())
    )
    respx.get("https://example.com/llms.txt").mock(return_value=httpx.Response(404))
    code, out, _ = run(capsys, "https://example.com/blog/p95", "-f", "json")
    assert code == 1
    t = json.loads(out)["targets"][0]
    rules = [d["rule_id"] for d in t["diagnostics"]]
    assert rules.count("E002") == 8 and "I001" in rules and "I003" in rules
    assert t["fetch"]["status"] == 200


@respx.mock
def test_site_url_enables_preflight_for_local_files(capsys, tmp_path):
    dist = tmp_path / "dist" / "docs"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text((FIXTURES / "clean_article.html").read_text())
    respx.get("https://example.com/robots.txt").mock(
        return_value=httpx.Response(200, text="User-agent: OAI-SearchBot\nDisallow: /docs/\n")
    )
    respx.get("https://example.com/llms.txt").mock(
        return_value=httpx.Response(200, text=(FIXTURES / "llms" / "valid.txt").read_text())
    )
    code, out, _ = run(
        capsys,
        str(dist / "index.html"),
        "--site-url",
        "https://example.com",
        "--site-root",
        str(tmp_path / "dist"),
        "-f",
        "json",
    )
    diags = json.loads(out)["targets"][0]["diagnostics"]
    assert [d["evidence"]["bot"] for d in diags if d["rule_id"] == "E002"] == ["OAI-SearchBot"]
    assert diags[0]["evidence"]["blocked_paths"] == ["/docs/"]


def test_setup_reports_existing_encoding(capsys):
    code, _, err = run(capsys, "setup")
    assert code == 0 and ("bundled" in err or "already cached" in err or "saved" in err)
