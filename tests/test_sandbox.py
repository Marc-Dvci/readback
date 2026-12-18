"""The sandbox that runs model-written readers: what it allows, what it refuses, and what it reports."""

import struct
from pathlib import Path

import pytest

from app.sandbox import check_code, run_reader

pytestmark = pytest.mark.timeout(60)


@pytest.fixture
def blob(tmp_path: Path) -> Path:
    p = tmp_path / "f.bin"
    p.write_bytes(b"HDR1" + struct.pack("<3d", 1.5, 2.5, 3.5) + b"tail")
    return p


GOOD = """
import struct
def read(data):
    vals = struct.unpack_from("<3d", data, 4)
    return {"fields": {"magic": data[0:4].decode("ascii")},
            "tables": {"t": {"columns": ["i", "v"], "rows": [[i, v] for i, v in enumerate(vals)]}}}
"""


def test_a_good_reader_runs_and_its_output_comes_back(blob: Path) -> None:
    r = run_reader(GOOD, [blob])
    assert r.ok
    assert r.main.fields == {"magic": "HDR1"}
    assert list(r.main.tables[0].columns[1].num) == [1.5, 2.5, 3.5]


def test_the_bytes_a_reader_uses_are_recorded(blob: Path) -> None:
    r = run_reader(GOOD, [blob])
    assert r.coverage[0] == [(0, 28)]


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ("import os\ndef read(d): return {}", "not allowed"),
        ("import socket\ndef read(d): return {}", "not allowed"),
        ("from subprocess import run\ndef read(d): return {}", "not allowed"),
        ("def read(d):\n    return open('x').read()", "not available"),
        ("def read(d):\n    return eval('1')", "not available"),
        ("def read(d):\n    return ().__class__.__subclasses__()", "not allowed"),
        ("x = 1", "must define a top-level function read"),
        ("def read(:", "SyntaxError"),
    ],
)
def test_static_check_refuses_unsafe_or_broken_code(code: str, message: str) -> None:
    problem = check_code(code)
    assert problem is not None and message in problem


def test_file_access_through_an_allowed_module_is_blocked_at_run_time(blob: Path) -> None:
    r = run_reader("import io\ndef read(d):\n    return io.open('C:/Windows/win.ini').read()", [blob])
    assert not r.ok and "blocked in the reader sandbox: open" in r.error


def test_gzip_cannot_open_a_path_either(blob: Path) -> None:
    r = run_reader("import gzip\ndef read(d):\n    return gzip.open('x')", [blob])
    assert not r.ok and "blocked" in r.error


def test_a_reader_that_never_returns_is_stopped(blob: Path) -> None:
    r = run_reader("def read(d):\n    while True:\n        pass", [blob], timeout=3)
    assert not r.ok and "longer than 3 s" in r.error


def test_an_exception_shows_the_reader_line_and_not_the_sandbox(blob: Path) -> None:
    r = run_reader("def read(d):\n    raise ValueError('bad offset 12')", [blob])
    assert not r.ok
    assert "reader.py line 2" in r.error and "ValueError: bad offset 12" in r.error
    assert "sandbox_runner" not in r.error


def test_each_file_succeeds_or_fails_on_its_own(blob: Path, tmp_path: Path) -> None:
    short = tmp_path / "short.bin"
    short.write_bytes(b"HDR1")
    r = run_reader(GOOD, [blob, short])
    assert r.ok
    assert r.outputs[1] is None and "struct.error" in r.errors[1]


def test_printed_text_comes_back_to_the_agent(blob: Path) -> None:
    r = run_reader("def read(d):\n    print('size', len(d))\n    return {'n': len(d)}", [blob])
    assert r.ok and "size 32" in r.printed


@pytest.mark.parametrize(
    "shape",
    [
        "{'t': {'columns': ['a', 'b'], 'rows': [[1, 'x'], [2, 'y']]}}",
        "{'t': {'a': [1, 2], 'b': ['x', 'y']}}",
        "{'t': [{'a': 1, 'b': 'x'}, {'a': 2, 'b': 'y'}]}",
    ],
)
def test_the_usual_table_shapes_are_accepted(blob: Path, shape: str) -> None:
    r = run_reader(f"def read(d):\n    return {{'tables': {shape}}}", [blob])
    assert r.ok
    t = r.main.tables[0]
    assert [c.name for c in t.columns] == ["a", "b"]
    assert list(t.columns[0].num) == [1, 2] and t.columns[1].text == ["x", "y"]


def test_nested_fields_are_flattened_and_bytes_become_text(blob: Path) -> None:
    r = run_reader("def read(d):\n    return {'fields': {'hdr': {'id': d[:4], 'v': [1, 2]}}}", [blob])
    assert r.ok and r.main.fields == {"hdr.id": "HDR1", "hdr.v[0]": 1, "hdr.v[1]": 2}


def test_a_reader_that_returns_no_dict_fails_with_a_clear_message(blob: Path) -> None:
    r = run_reader("def read(d):\n    return [1, 2]", [blob])
    assert not r.ok and "must return a dict" in r.error


def test_utf16_text_and_allowed_modules_work_inside_the_sandbox(blob: Path) -> None:
    code = (
        "import datetime, zlib\n"
        "def read(d):\n"
        "    s = 'Hi'.encode('utf-16-le').decode('utf-16-le')\n"
        "    return {'s': s, 'when': datetime.date(2006, 6, 17), 'crc': zlib.crc32(d)}"
    )
    r = run_reader(code, [blob])
    assert r.ok and r.main.fields["s"] == "Hi" and r.main.fields["when"] == "2006-06-17"
