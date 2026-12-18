"""Run model-written reader code away from the server process: a fresh interpreter, a time limit, checked imports.

The parent checks the code's imports before starting anything, so a refused module costs no process start. The
child (app/sandbox_runner.py) enforces the same allowlist at run time and blocks files, network and processes.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .output import ReaderOutput, decode

RUNNER = Path(__file__).resolve().with_name("sandbox_runner.py")
ALLOWED_IMPORTS = frozenset(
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
FORBIDDEN_NAMES = frozenset({"open", "exec", "eval", "compile", "__import__", "globals", "breakpoint", "input"})


@dataclass
class RunResult:
    """ok: the first file decoded. outputs[i] is None when file i failed; errors[i] then says why."""

    ok: bool
    outputs: list[ReaderOutput | None] = field(default_factory=list)
    coverage: list[list[tuple[int, int]]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    error: str = ""
    printed: str = ""
    seconds: float = 0.0

    @property
    def main(self) -> ReaderOutput:
        out = self.outputs[0] if self.outputs else None
        if out is None:
            raise ValueError("the reader did not decode the file")
        return out


def check_code(code: str, extra_modules: tuple[str, ...] = (), strict: bool = True) -> str | None:
    """Static check before running: it must parse, define read(), and import only allowed modules.

    strict=False keeps the import allowlist but allows dunder names, for parsers a compiler generated.
    """
    allowed = ALLOWED_IMPORTS | set(extra_modules)
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"SyntaxError: {e.msg} (line {e.lineno})"
    defines_read = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top not in allowed:
                    return f"import of {alias.name!r} is not allowed: use only {', '.join(sorted(ALLOWED_IMPORTS))}"
        elif isinstance(node, ast.ImportFrom):
            top = (node.module or "").split(".")[0]
            if node.level or top not in allowed:
                return f"import from {node.module!r} is not allowed: use only the standard library parsing modules"
        elif strict and isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            return f"{node.id}() is not available to readers: the file's bytes arrive as the argument of read()"
        elif (
            strict
            and isinstance(node, ast.Attribute)
            and node.attr.startswith("__")
            and node.attr not in {"__init__", "__name__"}
        ):
            return f"attribute {node.attr!r} is not allowed in readers"
        elif isinstance(node, ast.FunctionDef) and node.name == "read" and node.col_offset == 0:
            defines_read = True
    if not defines_read:
        return "the code must define a top-level function read(data) that returns a dict"
    return None


def run_reader(
    code: str, files: list[Path], timeout: float = 20.0, extra_modules: tuple[str, ...] = (), strict: bool = True
) -> RunResult:
    """Run `read()` on each file in a child interpreter. ok means the first file decoded."""
    problem = check_code(code, extra_modules, strict)
    if problem:
        return RunResult(ok=False, error=problem)
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="readback-") as tmp:
        tmpdir = Path(tmp)
        reader = tmpdir / "reader.py"
        reader.write_text(code, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k in {"SYSTEMROOT", "PATH", "TEMP", "TMP"}}
        env["PYTHONHASHSEED"] = "0"
        cmd = [
            sys.executable,
            "-I",
            "-X",
            "utf8",
            str(RUNNER),
            f"--allow={','.join(extra_modules)}",
            str(reader),
            str(tmpdir),
        ]
        cmd += [str(Path(f).resolve()) for f in files]
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            proc = subprocess.run(
                cmd, capture_output=True, timeout=timeout, env=env, cwd=tmpdir, creationflags=flags, check=False
            )
        except subprocess.TimeoutExpired:
            return RunResult(
                ok=False,
                error=f"the reader ran longer than {timeout:.0f} s and was stopped",
                seconds=time.perf_counter() - started,
            )
        seconds = time.perf_counter() - started
        if proc.returncode != 0:
            err_path = tmpdir / "error.txt"
            text = err_path.read_text(encoding="utf-8", errors="replace") if err_path.exists() else ""
            if not text:
                text = (proc.stderr or b"").decode("utf-8", "replace")[-3000:] or f"exit code {proc.returncode}"
            error, _, printed = text.partition("\n--- printed ---\n")
            return RunResult(ok=False, error=error.strip(), printed=printed.strip(), seconds=seconds)
        result = RunResult(ok=False, seconds=seconds)
        for i in range(len(files)):
            out_path, err_path = tmpdir / f"out{i}.bin", tmpdir / f"err{i}.txt"
            err_text = err_path.read_text(encoding="utf-8", errors="replace") if err_path.exists() else ""
            blob = out_path.read_bytes() if out_path.exists() else b""
            if err_text or not blob:
                error, _, printed = (err_text or "no output").partition("\n--- printed ---\n")
                result.outputs.append(None)
                result.coverage.append([])
                result.errors.append(error.strip())
                if i == 0:
                    result.printed = printed.strip()
                continue
            try:
                out, header = decode(blob)
            except (ValueError, KeyError) as e:
                result.outputs.append(None)
                result.coverage.append([])
                result.errors.append(f"unreadable reader output: {e}")
                continue
            result.outputs.append(out)
            result.coverage.append([(int(a), int(b)) for a, b in header.get("coverage", [])])
            result.errors.append("")
            if i == 0:
                result.printed = str(header.get("stdout", ""))
        result.ok = bool(result.outputs) and result.outputs[0] is not None
        if not result.ok and result.errors:
            result.error = result.errors[0]
        return result


def covered_bytes(ranges: list[tuple[int, int]]) -> int:
    return sum(b - a for a, b in ranges)
