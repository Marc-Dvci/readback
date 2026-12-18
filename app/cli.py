"""Command-line entry points: batch-decode files with a reader, and scan a file's bytes for structure."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from . import bytescan
from .export import safe_name, table_csv
from .output import ReaderOutput
from .sandbox import run_reader

CHUNK = 50
READBACK_MARKER = "# --- Added by Readback"


def _reader_code(path: Path) -> str:
    code = path.read_text(encoding="utf-8")
    lines = code.splitlines()
    for i, line in enumerate(lines):
        if line.startswith(READBACK_MARKER):
            return "\n".join(lines[:i]) + "\n"
    return code


def _write_outputs(out_dir: Path, file: Path, output: ReaderOutput) -> None:
    stem = file.stem
    for table in output.tables:
        (out_dir / f"{stem}.{safe_name(table.name)}.csv").write_text(table_csv(table), encoding="utf-8", newline="\n")
    (out_dir / f"{stem}.fields.json").write_text(
        json.dumps(output.fields, indent=2, ensure_ascii=False, default=str), encoding="utf-8", newline="\n"
    )


def _first_line(text: str) -> str:
    return text.strip().splitlines()[0] if text.strip() else "failed"


def run_batch(reader: Path, out_dir: Path, files: list[Path]) -> int:
    code = _reader_code(reader)
    out_dir.mkdir(parents=True, exist_ok=True)
    decoded = 0
    started = time.perf_counter()
    for start in range(0, len(files), CHUNK):
        chunk = files[start : start + CHUNK]
        result = run_reader(code, chunk, timeout=10.0 + len(chunk))
        for i, file in enumerate(chunk):
            output = result.outputs[i] if i < len(result.outputs) else None
            if output is None:
                error = result.errors[i] if i < len(result.errors) else result.error or "failed"
                print(f"{file.name}: {_first_line(error)}")
                continue
            _write_outputs(out_dir, file, output)
            decoded += 1
    elapsed = time.perf_counter() - started
    print(f"Decoded {decoded} of {len(files)} files in {elapsed:.2f} s. No model was called.")
    return 0 if decoded == len(files) else 1


def run_scan(file: Path) -> int:
    data = file.read_bytes()
    print(bytescan.summary(data, str(file)))
    candidates = [
        (start, end) for start, end, label in bytescan.regions(data) if label in ("low-entropy", "high-entropy")
    ]
    candidates = [(s, e) for s, e in candidates if e - s >= 512]
    candidates.sort(key=lambda r: r[1] - r[0], reverse=True)
    for start, end in candidates[:2]:
        print(f"Region 0x{start:x}-0x{end:x}:")
        print(bytescan.describe_guesses(bytescan.guess_types(data, start, end)))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    batch = sub.add_parser("batch", help="decode files with a reader")
    batch.add_argument("--reader", type=Path, required=True, help="reader Python file")
    batch.add_argument("--out", type=Path, required=True, help="output directory")
    batch.add_argument("files", nargs="+", type=Path)

    scan = sub.add_parser("scan", help="summarise a file's bytes and guess sample types")
    scan.add_argument("file", type=Path)

    args = parser.parse_args(argv)
    if args.command == "batch":
        return run_batch(args.reader, args.out, args.files)
    return run_scan(args.file)


if __name__ == "__main__":
    raise SystemExit(main())
