import codecs
from pathlib import Path

import httpx
import pytest
import respx

from geolint_ai.config import HttpConfig
from geolint_ai.errors import FetchError, InputError
from geolint_ai.fetchers.base import decode_html, site_path_for_file
from geolint_ai.fetchers.http import fetch_url, make_client, resolve_user_agent
from geolint_ai.fetchers.local import expand_targets, fetch_file
from geolint_ai.fetchers.preflight import PreflightCache


def test_decode_bom_meta_and_default():
    assert decode_html(codecs.BOM_UTF8 + "héllo".encode()) == "héllo"
    gbk = '<meta charset="gbk"><p>中文</p>'.encode("gbk")
    assert "中文" in decode_html(gbk)
    assert "中文" in decode_html("<p>中文</p>".encode("gbk"), header_charset="gbk")
    assert decode_html(b"\xff plain") == "� plain"


def test_site_path_mapping(tmp_path: Path):
    root = tmp_path / "dist"
    (root / "docs").mkdir(parents=True)
    assert site_path_for_file(root / "docs" / "api.html", root) == "/docs/api.html"
    assert site_path_for_file(root / "docs" / "index.html", root) == "/docs/"
    assert site_path_for_file(root / "index.html", root) == "/"
    assert site_path_for_file(root / "docs" / "api.html", None) == "/"


def test_expand_targets(tmp_path: Path, monkeypatch):
    (tmp_path / "a" / "b").mkdir(parents=True)
    for p in ("a/x.html", "a/b/y.html", "a/b/z.txt"):
        (tmp_path / p).write_text("<p>x</p>")
    monkeypatch.chdir(tmp_path)
    assert expand_targets(["a/**/*.html"]) == ["a/b/y.html", "a/x.html"]
    assert expand_targets(["a"]) == ["a/b/y.html", "a/x.html"]
    assert expand_targets(["https://e.com", "-"]) == ["https://e.com", "-"]
    assert expand_targets(["a/x.html", "a/x.html"]) == ["a/x.html"]
    with pytest.raises(InputError):
        expand_targets(["nope/*.html"])


def test_fetch_file_errors(tmp_path: Path):
    with pytest.raises(InputError, match="not found"):
        fetch_file(str(tmp_path / "missing.html"))


def test_user_agent_aliases():
    assert "OAI-SearchBot" in resolve_user_agent("oai-searchbot")
    assert resolve_user_agent("custom/1.0") == "custom/1.0"
    assert resolve_user_agent(None).startswith("geo-lint/")


@respx.mock
def test_fetch_url_follows_redirects_and_records_path():
    respx.get("https://example.com/old").mock(
        return_value=httpx.Response(301, headers={"location": "https://example.com/new?q=1"})
    )
    respx.get("https://example.com/new?q=1").mock(
        return_value=httpx.Response(200, html="<p>hi</p>")
    )
    cfg = HttpConfig()
    with make_client(cfg) as client:
        res = fetch_url("https://example.com/old", client, cfg)
    assert res.status == 200 and res.final_url == "https://example.com/new?q=1"
    assert res.site_path == "/new?q=1" and res.html == "<p>hi</p>"


@respx.mock
def test_fetch_url_truncates():
    respx.get("https://example.com/").mock(return_value=httpx.Response(200, content=b"x" * 5000))
    cfg = HttpConfig(max_body_bytes=1000)
    with make_client(cfg) as client:
        res = fetch_url("https://example.com/", client, cfg)
    assert res.truncated and res.byte_count == 1000


@respx.mock
def test_network_error_is_fetch_error():
    respx.get("https://example.com/").mock(side_effect=httpx.ConnectTimeout("boom"))
    cfg = HttpConfig()
    with make_client(cfg) as client, pytest.raises(FetchError, match="timed out"):
        fetch_url("https://example.com/", client, cfg)


@respx.mock
def test_preflight_is_fetched_once_per_origin():
    robots = respx.get("https://example.com/robots.txt").mock(
        return_value=httpx.Response(200, text="User-agent: *\nDisallow:")
    )
    llms = respx.get("https://example.com/llms.txt").mock(side_effect=httpx.ConnectError("x"))
    cfg = HttpConfig()
    with make_client(cfg) as client:
        cache = PreflightCache(client, cfg)
        first = cache.get("https://example.com")
        cache.get("https://example.com")
    assert robots.call_count == 1 and llms.call_count == 1
    assert first.robots.status == 200
    assert first.llms.status is None and first.llms.error == "ConnectError"
