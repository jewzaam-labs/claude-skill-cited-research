"""Path and slug validation, and the UTF-8 stdin contract of put_data."""

import io
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts import _data_paths, put_data, run_report


@pytest.fixture
def data_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(_data_paths, "DATA_ROOT", tmp_path)
    return tmp_path


def test_slug_with_trailing_newline_is_rejected(capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        _data_paths.validate_slug("topic\n")
    assert exc.value.code == 1


@pytest.mark.parametrize("rel", ["C:foo", "D:x/y.md", r"C:\x", r"\\host\share\x"])
def test_safe_target_rejects_windows_drive_and_unc(data_root, rel, capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        _data_paths.safe_target("topic", rel)
    assert exc.value.code == 1
    assert "invalid relative path" in capsys.readouterr().err


def test_run_report_rejects_traversal_slug(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(_data_paths, "DATA_ROOT", tmp_path / "root")
    monkeypatch.chdir(tmp_path)
    with patch.object(sys, "argv", ["run_report", "../../etc"]):
        with pytest.raises(SystemExit) as exc:
            run_report.main()
    assert exc.value.code == 1
    assert "invalid slug" in capsys.readouterr().err


def test_put_data_decodes_stdin_as_utf8(data_root: Path) -> None:
    (data_root / "topic").mkdir()
    # A cp1252 text layer would turn these bytes into mojibake.
    raw = io.TextIOWrapper(
        io.BytesIO("caf\u00e9 \u2014 ok".encode()), encoding="cp1252"
    )
    with patch.object(sys, "argv", ["put_data", "topic", "a.md"]):
        with patch.object(sys, "stdin", raw):
            put_data.main()
    written = (data_root / "topic" / "a.md").read_bytes()
    assert written == "caf\u00e9 \u2014 ok".encode()
