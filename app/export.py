"""What a verified decode leaves the user: a standalone reader, the data as CSV, and the header fields as JSON."""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import UTC, datetime

from .output import ReaderOutput, Table

CLI = """

# --- Added by Readback: run this file on any number of files of the same format -----------------------------------
def _readback_tables(result):
    tables = result.get("tables", {}) if isinstance(result, dict) else {}
    items = tables.items() if isinstance(tables, dict) else ((f"table{i}", t) for i, t in enumerate(tables))
    for name, t in items:
        if isinstance(t, dict) and "rows" in t:
            yield name, list(t.get("columns", [])), [list(r) if isinstance(r, (list, tuple)) else [r] for r in t["rows"]]
        elif isinstance(t, dict):
            cols = list(t)
            yield name, cols, [list(r) for r in zip(*(t[c] for c in cols))]
        elif t and isinstance(t[0], dict):
            cols = list(dict.fromkeys(k for r in t for k in r))
            yield name, cols, [[r.get(c) for c in cols] for r in t]
        else:
            yield name, [], [list(r) if isinstance(r, (list, tuple)) else [r] for r in t]


def _readback_main(argv=None):
    import argparse
    import csv
    import json
    import pathlib

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="+", type=pathlib.Path)
    ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("decoded"))
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    for path in args.files:
        result = read(path.read_bytes())
        stem = path.name.replace(".", "_")
        fields = result.get("fields", {}) if isinstance(result, dict) else {}
        (args.out / f"{stem}.fields.json").write_text(json.dumps(fields, indent=2, default=str), encoding="utf-8")
        for name, cols, rows in _readback_tables(result):
            with open(args.out / f"{stem}.{name}.csv", "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                if cols:
                    w.writerow(cols)
                w.writerows(rows)
        print(f"{path}: decoded")


if __name__ == "__main__":
    _readback_main()
"""


def standalone_reader(
    code: str, file_name: str, checks_matched: int, checks_total: int, when: datetime | None = None, model: str = ""
) -> str:
    when = when or datetime.now(UTC)
    by = f" with {model}" if model else ""
    doc = (
        f'"""Reader for files like {file_name}, written by Readback{by} on {when:%Y-%m-%d}.\n\n'
        f"Verified: it reproduces {checks_matched} of {checks_total} values the user could still see.\n"
        "Standard library only. Usage: python reader.py FILE [FILE ...] --out DIR\n"
        "Writes one CSV per table and the header fields as JSON for each file.\n"
        '"""\n\n'
    )
    body = code.strip("\n")
    if body.startswith(('"""', "'''")):
        quote = body[:3]
        end = body.find(quote, 3)
        if end > 0:
            body = body[end + 3 :].lstrip("\n")
    return doc + body + "\n" + CLI


_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")


def safe_name(name: str) -> str:
    return _SAFE.sub("_", name).strip("._") or "table"


def table_csv(table: Table) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow([c.name for c in table.columns])
    for i in range(table.rows):
        row: list[object] = []
        for c in table.columns:
            if i >= len(c):
                row.append("")
            elif c.numeric:
                v = float(c.num[i])
                row.append("" if v != v else (int(v) if v.is_integer() and abs(v) < 2**53 else repr(v)))
            else:
                row.append(c.text[i])
        w.writerow(row)
    return buf.getvalue()


def bundle(
    reader_source: str, out: ReaderOutput, stem: str, report: dict[str, object], ksy: str | None = None
) -> bytes:
    """A zip with the reader, the .ksy when there is one, each table as CSV, the fields and the check report."""
    mem = io.BytesIO()
    with zipfile.ZipFile(mem, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("reader.py", reader_source)
        if ksy:
            z.writestr(f"{stem}.ksy", ksy)
        z.writestr(f"{stem}.fields.json", json.dumps(out.fields, indent=2, ensure_ascii=False, default=str))
        for t in out.tables:
            z.writestr(f"{stem}.{safe_name(t.name)}.csv", table_csv(t))
        z.writestr("checks.json", json.dumps(report, indent=2, ensure_ascii=False))
    return mem.getvalue()
