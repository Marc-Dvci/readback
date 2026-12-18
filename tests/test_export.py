"""What the user keeps: the standalone reader runs on its own and writes CSV; the bundle holds everything."""

import csv
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

from app.export import bundle, safe_name, standalone_reader, table_csv
from app.output import Column, ReaderOutput, Table
from tests.helpers import FID, FID_READER, FID_SIBLING


def test_the_standalone_reader_decodes_files_from_the_command_line(tmp_path: Path) -> None:
    script = tmp_path / "reader.py"
    script.write_text(standalone_reader(FID_READER, FID.name, 5, 5), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(script), str(FID), str(FID_SIBLING), "--out", str(tmp_path / "out")],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    rows = list(csv.reader((tmp_path / "out" / "yellow_D_FID1A_ch.signal.csv").open(encoding="utf-8")))
    assert rows[0] == ["time_min", "pA"] and len(rows) == 10198
    fields = json.loads((tmp_path / "out" / "pink_D_DAD1A_ch.fields.json").read_text(encoding="utf-8"))
    assert "method" in fields


def test_the_standalone_reader_says_what_it_was_verified_against() -> None:
    src = standalone_reader('"""old doc"""\n' + FID_READER, "x.ch", 4, 5, model="deepseek-v4p1-flash")
    assert src.startswith('"""Reader for files like x.ch, written by Readback with deepseek-v4p1-flash')
    assert "reproduces 4 of 5 values" in src
    assert "old doc" not in src


def test_table_csv_writes_integers_plainly_and_floats_exactly() -> None:
    t = Table("t", [Column("n", True, num=np.array([1.0, 2.5, np.nan])), Column("s", False, text=["a", "b", "c"])])
    rows = list(csv.reader(io.StringIO(table_csv(t))))
    assert rows == [["n", "s"], ["1", "a"], ["2.5", "b"], ["", "c"]]


def test_bundle_holds_the_reader_the_tables_the_fields_and_the_report() -> None:
    out = ReaderOutput(fields={"method": "A.M"}, tables=[Table("sig", [Column("v", True, num=np.array([1.0]))])])
    z = zipfile.ZipFile(io.BytesIO(bundle("code", out, "run1", {"matched": 1})))
    assert sorted(z.namelist()) == ["checks.json", "reader.py", "run1.fields.json", "run1.sig.csv"]
    assert json.loads(z.read("run1.fields.json")) == {"method": "A.M"}


@pytest.mark.parametrize(("name", "safe"), [("a b/c.csv", "a_b_c.csv"), ("../../x", "x"), ("", "table")])
def test_safe_name_keeps_file_names_inside_their_folder(name: str, safe: str) -> None:
    assert safe_name(name) == safe
