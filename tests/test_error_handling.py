"""Failure-path tests for fetch_url and multi_search."""

import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts import _data_paths, fetch_url, multi_search


@pytest.fixture
def data_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(_data_paths, "DATA_ROOT", tmp_path)
    return tmp_path


def _boom(exc: BaseException):
    def _raise(*_a: object, **_k: object) -> None:
        raise exc

    return _raise


def test_ref_denylist_matches_host_suffix_not_substring() -> None:
    html = (
        '<a class="external" href="https://netflix.com/a">k</a>'
        '<a class="external" href="https://x.com/a">x</a>'
        '<a class="external" href="https://commons.wikimedia.org/a">w</a>'
        '<a class="external" href="https://web.archive.org/web/1/a">w</a>'
        '<a class="external" href="https://archive.org/details/a">k</a>'
    )
    urls = fetch_url.extract_reference_urls(html, "https://en.wikipedia.org/wiki/A")
    assert urls == ["https://netflix.com/a", "https://archive.org/details/a"]


def test_batch_continues_after_rejected_request(
    data_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (data_root / "topic").mkdir()
    calls: list[str] = []

    def fake_fetch_one(slug: str, rel: str, url: str) -> str:
        calls.append(url)
        if "bad" in url:
            raise SystemExit(1)
        return f"OK\t{rel}"

    with patch.object(fetch_url, "fetch_one", fake_fetch_one):
        fetch_url.run_batch("topic", ["http://bad.test/a\n", "http://ok.test/b\n"])
    assert len(calls) == 2
    err = capsys.readouterr().err
    assert "ok=1 failed=1" in err


def test_batch_abort_names_url_and_prints_summary(
    data_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def fake_fetch_one(slug: str, rel: str, url: str) -> str:
        if "down" in url:
            raise SystemExit(3)
        return f"OK\t{rel}"

    with patch.object(fetch_url, "fetch_one", fake_fetch_one):
        with pytest.raises(SystemExit) as exc:
            fetch_url.run_batch("topic", ["http://ok.test/a\n", "http://down.test/b\n"])
    assert exc.value.code == 3
    err = capsys.readouterr().err
    assert "batch aborted at http://down.test/b" in err
    assert "ok=1 failed=0" in err


def _run_main(argv: list[str]) -> dict:
    buf = io.StringIO()
    with patch.object(sys, "argv", ["multi_search", *argv]):
        with redirect_stdout(buf):
            multi_search.main()
    return json.loads(buf.getvalue())


def _working(_query: str, _limit: int, **_kw: object) -> dict:
    return {
        "results": [
            {"url": "https://a.example", "title": "a", "snippet": "", "wave": "A"}
        ],
        "coverage": {
            "single_wave": True,
            "waves_ok": ["A"],
            "waves_failed": [],
            "wave_a_backends": "x",
            "wave_b_backends": "y",
        },
    }


@pytest.mark.parametrize("exc", [RuntimeError("down"), SystemExit(1)])
def test_failed_engine_is_recorded_in_payload(exc: BaseException) -> None:
    engines = {"ddg": _boom(exc), "other": _working}
    with patch.object(multi_search, "ENGINE_FUNCTIONS", engines):
        with patch.object(multi_search, "SUPPORTED_ENGINES", {"ddg", "other"}):
            payload = _run_main(["--query", "x", "--engines", "ddg,other"])
    assert len(payload["results"]) == 1
    failed = payload["coverage"]["waves_failed"]
    assert [f["wave"] for f in failed] == ["ddg"]


def test_scholarly_source_failure_is_recorded_in_payload() -> None:
    def fake_fetch_json(url: str) -> dict:
        if "openalex" in url:
            raise RuntimeError("502 upstream error")
        return {"message": {"items": [{"URL": "https://doi.org/1", "title": ["C"]}]}}

    with patch.object(multi_search, "_fetch_json", side_effect=fake_fetch_json):
        payload = multi_search.search_scholarly("q", 5)
    failed = payload["coverage"]["waves_failed"]
    assert any(f["backends"] == "openalex" for f in failed)


def test_systemexit_error_names_exit_code() -> None:
    with patch.object(
        multi_search,
        "ENGINE_FUNCTIONS",
        {"ddg": _boom(SystemExit(1)), "other": _working},
    ):
        with patch.object(multi_search, "SUPPORTED_ENGINES", {"ddg", "other"}):
            payload = _run_main(["--query", "x", "--engines", "ddg,other"])
    err = payload["coverage"]["waves_failed"][0]["error"]
    assert "code 1" in err


def test_denylist_ignores_port_and_userinfo() -> None:
    p = fetch_url._RefExtractor("example.org")
    p.feed('<a href="https://user@web.archive.org:8443/web/1/x">a</a>')
    p.feed('<a href="https://example.org:8080/y">b</a>')
    assert p.urls() == []
