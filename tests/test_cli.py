"""Integration tests for the command-line entry points in app/cli.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.cli import main
from app.export import standalone_reader
from tests.helpers import FID, FID_READER, FID_SIBLING

pytestmark = pytest.mark.integration


def _write_reader(tmp_path: Path, code: str) -> Path:
    reader = tmp_path / "reader.py"
    reader.write_text(code, encoding="utf-8")
    return reader


def test_batch_decodes_both_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    reader = _write_reader(tmp_path, FID_READER)
    out = tmp_path / "out"
    code = main(["batch", "--reader", str(reader), "--out", str(out), str(FID), str(FID_SIBLING)])
    assert code == 0
    assert (out / f"{FID.stem}.signal.csv").is_file()
    assert (out / f"{FID_SIBLING.stem}.signal.csv").is_file()
    assert (out / f"{FID.stem}.fields.json").is_file()
    printed = capsys.readouterr().out
    assert "Decoded 2 of 2 files in " in printed
    assert "No model was called." in printed


def test_batch_names_a_junk_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    reader = _write_reader(tmp_path, FID_READER)
    junk = tmp_path / "junk.bin"
    junk.write_bytes(b"0123456789")
    out = tmp_path / "out"
    code = main(["batch", "--reader", str(reader), "--out", str(out), str(FID), str(junk)])
    assert code == 1
    printed = capsys.readouterr().out
    assert "junk.bin: " in printed
    assert "Decoded 1 of 2 files in " in printed
    assert (out / f"{FID.stem}.signal.csv").is_file()
    assert not (out / "junk.signal.csv").exists()


def test_batch_accepts_standalone_reader(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    reader = _write_reader(tmp_path, standalone_reader(FID_READER, FID.name, 1, 1))
    out = tmp_path / "out"
    code = main(["batch", "--reader", str(reader), "--out", str(out), str(FID)])
    assert code == 0
    assert (out / f"{FID.stem}.signal.csv").is_file()
    assert "Decoded 1 of 1 files in " in capsys.readouterr().out


def test_scan_prints_summary_and_guess(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["scan", str(FID)])
    assert code == 0
    printed = capsys.readouterr().out
    assert f"Size: {FID.stat().st_size} bytes" in printed
    assert "f8le" in printed
    assert "Region 0x" in printed
