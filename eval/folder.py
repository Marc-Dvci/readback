"""Decode a whole folder with one saved reader, no model, and score every file against the reference reader.

    python -m eval.folder --reader eval/runs/nexus-auto/mitbih-212/reader.py --format mitbih --out eval/results/folder-mitbih
        path/to/mitdb/*.dat

The reader runs in the sandbox, as in the app. Each file's series are compared value by value with the open-source
reference reader for its format (the same readers that built the case set; requirements-eval.txt).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from app.cli import _reader_code  # noqa: E402
from app.sandbox import run_reader  # noqa: E402
from cases.build_cases import abf, chemstation, dbase, mitdb, spc  # noqa: E402
from eval.score import score_file  # noqa: E402

REFERENCES = {
    "mitbih": lambda p: mitdb(p)[1],
    "chemstation": lambda p: chemstation(p)[1],
    "abf": lambda p: abf(p)[1],
    "spc": lambda p: spc(p)[1],
    "dbase": lambda p: dbase(p)[1],
}
CHUNK = 12


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reader", type=Path, required=True)
    ap.add_argument("--format", choices=sorted(REFERENCES), required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("files", nargs="+", type=Path)
    args = ap.parse_args()
    code = _reader_code(args.reader)
    files = sorted(args.files)
    rows: list[dict[str, Any]] = []
    decode_seconds = 0.0
    for start in range(0, len(files), CHUNK):
        chunk = files[start : start + CHUNK]
        t0 = time.perf_counter()
        result = run_reader(code, chunk, timeout=60 + 10 * len(chunk))
        decode_seconds += time.perf_counter() - t0
        for i, f in enumerate(chunk):
            out = result.outputs[i] if i < len(result.outputs) else None
            ref = {k: v for k, v in REFERENCES[args.format](f).items()}
            fs = score_file(ref, out)
            rows.append(
                {
                    "file": f.name,
                    "decoded": out is not None,
                    "values": fs.values,
                    "matched": fs.matched,
                    "error": "" if out is not None else (result.errors[i] if i < len(result.errors) else "")[:200],
                }
            )
            print(f"{f.name}: {fs.matched:,} of {fs.values:,} values match the reference", flush=True)
    total = sum(r["values"] for r in rows)
    matched = sum(r["matched"] for r in rows)
    exact = sum(1 for r in rows if r["values"] and r["matched"] == r["values"])
    size = sum(f.stat().st_size for f in files)
    summary = {
        "reader": str(args.reader),
        "format": args.format,
        "files": len(rows),
        "decoded": sum(r["decoded"] for r in rows),
        "files_exact": exact,
        "values": total,
        "matched": matched,
        "bytes": size,
        "decode_seconds": round(decode_seconds, 2),
        "rows": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.with_suffix(".json").write_text(json.dumps(summary, indent=2), encoding="utf-8", newline="\n")
    line = (
        f"{exact} of {len(rows)} files decoded with every value equal to the reference reader: "
        f"{matched:,} of {total:,} values, {size / 1e6:.1f} MB, in {decode_seconds:.1f} s of decoding, no model."
    )
    args.out.with_suffix(".md").write_text(
        f"# Folder decode: {args.format}\n\n{line}\n", encoding="utf-8", newline="\n"
    )
    print(line)
    _ = np  # numpy is imported for the reference readers' arrays


if __name__ == "__main__":
    main()
