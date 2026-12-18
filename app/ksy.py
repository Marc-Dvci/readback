"""The format as a Kaitai Struct spec: compiled with the official compiler, run in the sandbox, checked against the reader.

A .ksy describes what is stored, so it can be compiled into parsers for a dozen languages. Readback keeps a .ksy only
when it compiles, parses the whole file, and covers the bytes the verified reader reads.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .sandbox import RunResult, run_reader

KSC_DIR = Path(__file__).resolve().parents[1] / "tools" / "ksc"
CLASS = re.compile(r"^class (\w+)\(KaitaiStruct\):", re.MULTILINE)

FLATTEN = """

from kaitaistruct import KaitaiStruct as _RbStruct


def _rb_scalar(v):
    if isinstance(v, (bytes, bytearray)):
        return bytes(v).decode("latin-1") if len(v) <= 256 else "<%d bytes>" % len(v)
    if hasattr(v, "name") and hasattr(v, "value"):
        return v.name
    return v


def _rb_flat(obj, prefix, fields, tables, spans, depth):
    if depth > 8:
        return
    names = [n for n in vars(obj) if not n.startswith("_")]
    names += [n for n, a in vars(type(obj)).items() if isinstance(a, property) and not n.startswith("_")]
    dbg = getattr(obj, "_debug", None) or {}
    for n in names:
        key = prefix + n
        try:
            v = getattr(obj, n)
        except Exception as e:
            fields[key] = "error: %s" % (str(e)[:120],)
            continue
        d = dbg.get(n) or dbg.get("_m_" + n)
        if d and "start" in d and "end" in d:
            spans.append([d["start"], d["end"], key])
        if isinstance(v, _RbStruct):
            _rb_flat(v, key + ".", fields, tables, spans, depth + 1)
        elif isinstance(v, list):
            if v and isinstance(v[0], _RbStruct):
                rows, cols = [], []
                for item in v:
                    f = {}
                    _rb_flat(item, "", f, {}, spans, depth + 1)
                    for c in f:
                        if c not in cols:
                            cols.append(c)
                    rows.append(f)
                tables[key] = {"columns": cols, "rows": [[r.get(c) for c in cols] for r in rows]}
            else:
                tables[key] = {"columns": [n], "rows": [[_rb_scalar(x)] for x in v]}
        else:
            fields[key] = _rb_scalar(v)


def read(data):
    from kaitaistruct import KaitaiStream, BytesIO

    obj = __ROOT__(KaitaiStream(BytesIO(bytes(data))))
    obj._read()
    fields, tables, spans = {}, {}, []
    _rb_flat(obj, "", fields, tables, spans, 0)
    return {"fields": fields, "tables": tables, "spans": spans}
"""


@dataclass
class KsyResult:
    ok: bool
    stage: str  # "compile", "parse", "coverage" or "checked"
    error: str = ""
    python: str = ""
    run: RunResult | None = None
    agreement: float = 0.0
    spans: list[list[object]] = field(default_factory=list)


def available() -> bool:
    return shutil.which("node") is not None and (KSC_DIR / "node_modules" / "kaitai-struct-compiler").is_dir()


def compile_ksy(text: str, timeout: float = 60.0) -> tuple[str | None, str]:
    """Return (Python source, "") or (None, the compiler's message)."""
    node = shutil.which("node")
    if node is None:
        return None, "node is not installed"
    try:
        proc = subprocess.run(
            [node, str(KSC_DIR / "compile.mjs"), "--debug"],
            input=text.encode("utf-8"),
            capture_output=True,
            timeout=timeout,
            cwd=KSC_DIR,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, "the Kaitai compiler timed out"
    try:
        out = json.loads(proc.stdout.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return None, (proc.stderr.decode("utf-8", "replace") or "the Kaitai compiler failed")[-1500:]
    if not out.get("ok"):
        return None, str(out.get("error", "the Kaitai compiler failed"))[-1500:]
    files: dict[str, str] = out["files"]
    return "\n\n".join(files.values()), ""


def parser_code(python: str) -> str | None:
    m = CLASS.search(python)
    if m is None:
        return None
    return python + FLATTEN.replace("__ROOT__", m.group(1))


def merge(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for a, b in sorted((int(a), int(b)) for a, b in ranges if b > a):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def overlap(x: list[tuple[int, int]], y: list[tuple[int, int]]) -> int:
    """Bytes in both sets of ranges."""
    x, y = merge(x), merge(y)
    i = j = total = 0
    while i < len(x) and j < len(y):
        a, b = max(x[i][0], y[j][0]), min(x[i][1], y[j][1])
        total += max(0, b - a)
        if x[i][1] < y[j][1]:
            i += 1
        else:
            j += 1
    return total


def check_ksy(text: str, path: Path, reader_coverage: list[tuple[int, int]]) -> KsyResult:
    """Compile, run on the file, and measure how much of what the reader reads the .ksy describes."""
    python, err = compile_ksy(text)
    if python is None:
        return KsyResult(False, "compile", err)
    code = parser_code(python)
    if code is None:
        return KsyResult(False, "compile", "the compiled .ksy has no top-level type", python)
    run = run_reader(code, [path], timeout=60, extra_modules=("kaitaistruct",), strict=False)
    if not run.ok:
        return KsyResult(False, "parse", run.error, python, run)
    spans: list[list[object]] = [list(s) for s in run.main.spans]
    reader_total = sum(b - a for a, b in merge(reader_coverage))
    ksy_ranges = [(a, b) for a, b, _ in run.main.spans]
    agreement = overlap(reader_coverage, ksy_ranges) / reader_total if reader_total else 0.0
    if agreement < 0.9:
        return KsyResult(
            False,
            "coverage",
            f"the .ksy describes {agreement:.0%} of the bytes the reader reads",
            python,
            run,
            agreement,
            spans,
        )
    return KsyResult(True, "checked", "", python, run, agreement, spans)
