"""Runs one model-written reader on one or more files, in its own Python process.

Started by app/sandbox.py as `python -I sandbox_runner.py <reader.py> <out-dir> <file> [<file> ...]`. It imports
nothing from the project, so `-I` (no user site, no current directory on the path) keeps it self-contained.

Before the reader's code runs, the runner:
- opens its output files, then arms an audit hook that refuses every later file open, network use, process start
  and native library load;
- gives the reader an `__import__` that admits only the standard-library modules in ALLOWED;
- on Linux, caps memory and CPU time.
The reader gets each file's bytes as a `bytes` subclass that records which offsets it read, which feeds the hex map.
"""

from __future__ import annotations

import array
import builtins
import io
import json
import linecache
import math
import os
import struct
import sys
import traceback

ALLOWED = frozenset(
    {
        "struct",
        "math",
        "datetime",
        "re",
        "zlib",
        "io",
        "array",
        "itertools",
        "collections",
        "functools",
        "codecs",
        "binascii",
        "bisect",
        "decimal",
        "fractions",
        "statistics",
        "string",
        "typing",
        "dataclasses",
        "enum",
        "calendar",
        "operator",
        "base64",
        "lzma",
        "bz2",
        "gzip",
        "time",
        "copy",
        "heapq",
        "numbers",
        "abc",
        "__future__",
    }
)
BLOCKED_EVENTS = (
    "open",
    "os.listdir",
    "os.scandir",
    "os.remove",
    "os.rename",
    "os.rmdir",
    "os.mkdir",
    "os.chdir",
    "os.system",
    "os.exec",
    "os.spawn",
    "os.posix_spawn",
    "os.fork",
    "os.kill",
    "os.startfile",
    "subprocess.Popen",
    "socket.",
    "ctypes.",
    "urllib.",
    "shutil.",
    "winreg.",
    "msvcrt.",
    "sys.addaudithook",
    "os.putenv",
    "os.unsetenv",
)
MAX_NUMERIC_CELLS = 40_000_000
MAX_TEXT_CELLS = 2_000_000
MAX_FIELDS = 5000

_armed = [False]
_allowed = [ALLOWED]


def _audit(event: str, args: tuple[object, ...]) -> None:
    if _armed[0] and event.startswith(BLOCKED_EVENTS):
        raise PermissionError(f"blocked in the reader sandbox: {event}")


class Tracked(bytes):
    """bytes that remember which offsets were read."""

    _mask: bytearray

    def __getitem__(self, key):  # type: ignore[no-untyped-def, override]
        n = len(self)
        if isinstance(key, slice):
            start, stop, step = key.indices(n)
            if step == 1 and stop > start:
                self._mask[start:stop] = b"\x01" * (stop - start)
            elif stop != start:
                for i in range(start, stop, step):
                    self._mask[i] = 1
        elif isinstance(key, int):
            self._mask[key if key >= 0 else n + key] = 1
        return bytes.__getitem__(self, key)

    def __iter__(self):  # type: ignore[no-untyped-def, override]
        self._mask[:] = b"\x01" * len(self)
        return bytes.__iter__(self)


def _mark(buf: object, offset: int, size: int) -> None:
    if isinstance(buf, Tracked) and size > 0:
        n = len(buf)
        start = offset if offset >= 0 else n + offset
        stop = min(n, start + size)
        if stop > start:
            buf._mask[start:stop] = b"\x01" * (stop - start)


class _Struct(struct.Struct):
    def unpack_from(self, buffer, offset=0):  # type: ignore[no-untyped-def, override]
        _mark(buffer, offset, self.size)
        return struct.Struct.unpack_from(self, buffer, offset)

    def iter_unpack(self, buffer):  # type: ignore[no-untyped-def, override]
        _mark(buffer, 0, len(buffer))
        return struct.Struct.iter_unpack(self, buffer)


def _unpack_from(fmt, buffer, offset=0):  # type: ignore[no-untyped-def]
    _mark(buffer, offset, struct.calcsize(fmt))
    return struct.unpack_from(fmt, buffer, offset)


def _iter_unpack(fmt, buffer):  # type: ignore[no-untyped-def]
    _mark(buffer, 0, len(buffer))
    return struct.iter_unpack(fmt, buffer)


class _StructModule:
    """`import struct` inside a reader gets this: the same API, with reads recorded."""

    error = struct.error
    Struct = _Struct
    pack = staticmethod(struct.pack)
    pack_into = staticmethod(struct.pack_into)
    unpack = staticmethod(struct.unpack)
    calcsize = staticmethod(struct.calcsize)
    unpack_from = staticmethod(_unpack_from)
    iter_unpack = staticmethod(_iter_unpack)


_real_import = builtins.__import__


def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):  # type: ignore[no-untyped-def]
    top = name.split(".")[0]
    if level != 0 or top not in _allowed[0]:
        raise ImportError(f"module {name!r} is not available to readers (standard library parsing modules only)")
    if top == "struct":
        return _StructModule
    return _real_import(name, globals, locals, fromlist, level)


def _scalar(v: object) -> object:
    if v is None or isinstance(v, (bool, int, str)):
        if isinstance(v, int) and not isinstance(v, bool) and abs(v) > 2**63:
            return float(v)
        return v
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, (bytes, bytearray)):
        return bytes(v).decode("latin-1")
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return str(v)


def _flatten_fields(obj: object, prefix: str, out: dict[str, object]) -> None:
    if len(out) >= MAX_FIELDS:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            _flatten_fields(v, f"{prefix}.{k}" if prefix else str(k), out)
    elif isinstance(obj, (list, tuple)) and len(obj) <= 64:
        for i, v in enumerate(obj):
            _flatten_fields(v, f"{prefix}[{i}]", out)
    elif isinstance(obj, (list, tuple)):
        out[prefix] = f"<list of {len(obj)} values>"
    else:
        out[prefix] = _scalar(obj)


def _is_number(v: object) -> bool:
    return v is None or (isinstance(v, (int, float)) and not isinstance(v, complex))


def _table_columns(obj: object) -> list[tuple[str, list[object]]] | None:
    """Accept the usual shapes of a table and return its columns."""
    if isinstance(obj, dict) and "rows" in obj:
        rows = list(obj["rows"])
        names = [str(c) for c in obj.get("columns", [])]
        width = max((len(r) for r in rows if isinstance(r, (list, tuple))), default=len(names))
        names += [f"c{i}" for i in range(len(names), width)]
        cols: list[tuple[str, list[object]]] = [(n, []) for n in names]
        for r in rows:
            cells = list(r) if isinstance(r, (list, tuple)) else [r]
            for i in range(width):
                cols[i][1].append(cells[i] if i < len(cells) else None)
        return cols
    if isinstance(obj, dict) and obj and all(isinstance(v, (list, tuple, array.array)) for v in obj.values()):
        return [(str(k), list(v)) for k, v in obj.items()]
    if isinstance(obj, (list, tuple)) and obj and all(isinstance(r, dict) for r in obj):
        names: list[str] = []
        for r in obj:
            for k in r:
                if str(k) not in names:
                    names.append(str(k))
        return [(n, [r.get(n) for r in obj]) for n in names]
    if isinstance(obj, (list, tuple, array.array)) and obj and all(isinstance(r, (list, tuple)) for r in obj):
        width = max(len(r) for r in obj)
        return [(f"c{i}", [r[i] if i < len(r) else None for r in obj]) for i in range(width)]
    if isinstance(obj, (list, tuple, array.array)) and obj and all(_is_number(v) for v in obj):
        return [("value", list(obj))]
    return None


def _encode(result: object, coverage: list[list[int]], stdout: str) -> bytes:
    if not isinstance(result, dict):
        raise TypeError(f"read() must return a dict, got {type(result).__name__}")
    fields: dict[str, object] = {}
    raw_tables: list[tuple[str, object]] = []
    spans: list[list[object]] = []
    for key, value in result.items():
        if key == "fields":
            _flatten_fields(value, "", fields)
        elif key == "tables":
            if isinstance(value, dict):
                raw_tables.extend((str(k), v) for k, v in value.items())
            elif isinstance(value, (list, tuple)):
                raw_tables.extend((f"table{i}", v) for i, v in enumerate(value))
        elif key == "spans":
            for s in value or []:
                if isinstance(s, (list, tuple)) and len(s) >= 2:
                    spans.append([int(s[0]), int(s[1]), str(s[2]) if len(s) > 2 else ""])
                elif isinstance(s, dict) and "start" in s:
                    spans.append([int(s["start"]), int(s.get("end", s["start"])), str(s.get("label", ""))])
        elif _table_columns(value) is not None and not isinstance(value, (str, bytes)):
            raw_tables.append((str(key), value))
        else:
            _flatten_fields(value, str(key), fields)
    blob = bytearray()
    tables_out = []
    num_cells = text_cells = 0
    for name, obj in raw_tables:
        cols = _table_columns(obj)
        if cols is None:
            raise TypeError(f"table {name!r} is not a table: use {{'columns': [...], 'rows': [[...], ...]}}")
        cols_out = []
        for cname, values in cols:
            if all(_is_number(v) for v in values):
                num_cells += len(values)
                if num_cells > MAX_NUMERIC_CELLS:
                    raise MemoryError("the reader returned more than 40 million numbers")
                arr = array.array("d", (float("nan") if v is None else float(v) for v in values))
                cols_out.append({"name": cname, "kind": "num", "offset": len(blob), "nbytes": len(arr) * 8})
                blob += arr.tobytes() if sys.byteorder == "little" else _swap(arr)
            else:
                text_cells += len(values)
                if text_cells > MAX_TEXT_CELLS:
                    raise MemoryError("the reader returned more than 2 million text cells")
                cols_out.append({"name": cname, "kind": "str", "values": [_text(v) for v in values]})
        tables_out.append({"name": name, "columns": cols_out})
    header = json.dumps(
        {"fields": fields, "tables": tables_out, "spans": spans[:2000], "coverage": coverage, "stdout": stdout},
        ensure_ascii=False,
    ).encode("utf-8")
    return struct.pack("<Q", len(header)) + header + bytes(blob)


def _swap(arr: array.array) -> bytes:  # pragma: no cover - big-endian hosts only
    a = array.array("d", arr)
    a.byteswap()
    return a.tobytes()


def _text(v: object) -> str:
    s = _scalar(v)
    return "" if s is None else str(s)


def _ranges(mask: bytearray) -> list[list[int]]:
    out: list[list[int]] = []
    i, n = 0, len(mask)
    while i < n:
        j = mask.find(b"\x01", i)
        if j < 0:
            break
        k = mask.find(b"\x00", j)
        k = n if k < 0 else k
        out.append([j, k])
        i = k
    return out


def _limit_resources() -> None:
    try:
        import resource  # Linux and macOS only
    except ImportError:
        return
    mem = 2 * 1024**3
    resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
    resource.setrlimit(resource.RLIMIT_CPU, (60, 60))


CODECS = (
    "ascii",
    "latin-1",
    "utf-8",
    "utf-8-sig",
    "utf-16",
    "utf-16-le",
    "utf-16-be",
    "utf-32",
    "utf-32-le",
    "utf-32-be",
    "cp1252",
    "cp1250",
    "cp1251",
    "cp437",
    "cp850",
    "mac-roman",
    "iso8859-2",
    "iso8859-15",
    "shift_jis",
    "gbk",
)


def _preload() -> None:
    """Import every allowed module and codec now: once the hook is armed, loading a module from disk is refused."""
    for name in sorted(_allowed[0]):
        try:
            _real_import(name)
        except ImportError:  # pragma: no cover - every allowed module ships with CPython
            pass
    _real_import("collections.abc")
    for enc in CODECS:
        try:
            "a".encode(enc).decode(enc)
        except LookupError:  # pragma: no cover
            pass


def _format_error(e: BaseException) -> str:
    """The error as the agent should see it: only the reader's own lines, then the exception."""
    frames = [f for f in traceback.extract_tb(e.__traceback__) if f.filename == "reader.py"]
    lines = [f"  reader.py line {f.lineno}, in {f.name}: {(f.line or '').strip()}" for f in frames[-6:]]
    kind = type(e).__name__ if type(e).__module__ == "builtins" else f"{type(e).__module__}.{type(e).__name__}"
    return "\n".join([*lines, f"{kind}: {e}"])[-6000:]


def _open_write(path: str) -> int:
    return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0))


def main() -> int:
    """Exit 0 when the code loaded; each file then has out<i>.bin or err<i>.txt. Exit 1 when the code itself failed."""
    allow_arg, reader_path, out_dir, *files = sys.argv[1:]
    extra = {m for m in allow_arg.removeprefix("--allow=").split(",") if m}
    _allowed[0] = ALLOWED | extra
    with open(reader_path, encoding="utf-8") as fh:
        code = fh.read()
    datas = []
    for f in files:
        with open(f, "rb") as fh:
            datas.append(fh.read())
    outs = [_open_write(os.path.join(out_dir, f"out{i}.bin")) for i in range(len(files))]
    errs = [_open_write(os.path.join(out_dir, f"err{i}.txt")) for i in range(len(files))]
    load_err = _open_write(os.path.join(out_dir, "error.txt"))
    linecache.cache["reader.py"] = (len(code), None, code.splitlines(True), "reader.py")
    _preload()
    _limit_resources()
    sys.addaudithook(_audit)
    safe_builtins = dict(vars(builtins))
    safe_builtins["__import__"] = _guarded_import
    for name in ("open", "input", "breakpoint", "exit", "quit", "help", "compile", "eval", "exec"):
        safe_builtins.pop(name, None)
    captured = io.StringIO()
    sys.stdout = captured
    _armed[0] = True
    namespace: dict[str, object] = {"__builtins__": safe_builtins, "__name__": "reader"}
    try:
        exec(compile(code, "reader.py", "exec"), namespace)
        read = namespace.get("read")
        if not callable(read):
            raise NameError("the reader must define read(data) and return a dict")
    except BaseException as e:  # noqa: BLE001 - every failure goes back to the agent as text
        os.write(load_err, (_format_error(e) + "\n--- printed ---\n" + captured.getvalue()[-2000:]).encode())
        return 1
    for i, data in enumerate(datas):
        tracked = Tracked(data)
        tracked._mask = bytearray(len(data))
        try:
            result = read(tracked)
            blob = _encode(result, _ranges(tracked._mask), captured.getvalue()[-4000:])
        except BaseException as e:  # noqa: BLE001
            text = _format_error(e) + "\n--- printed ---\n" + captured.getvalue()[-2000:]
            os.write(errs[i], text.encode("utf-8", "replace"))
        else:
            os.write(outs[i], blob)
        captured.seek(0)
        captured.truncate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
