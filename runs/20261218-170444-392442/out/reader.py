"""Reader for files like ne_110m_admin_0_countries.dbf, written by Readback with deepseek-v4p1-flash-1214-ultrafast on 2026-12-18.

Verified: it reproduces 3 of 3 values the user could still see.
Standard library only. Usage: python reader.py FILE [FILE ...] --out DIR
Writes one CSV per table and the header fields as JSON for each file.
"""

import struct

def read(data: bytes) -> dict:
    nrec = struct.unpack_from("<I", data, 4)[0]
    hdrlen, reclen = struct.unpack_from("<HH", data, 8)
    off = 32
    fields = []
    while data[off] != 0x0D:
        name = data[off:off+11].split(b"\0")[0].decode("latin1")
        typ = chr(data[off+11])
        flen = data[off+16]
        fdec = data[off+17]
        fields.append((name, typ, flen, fdec))
        off += 32
    cols = [f[0] for f in fields]
    rows = []
    pos = hdrlen
    for i in range(nrec):
        rec = data[pos:pos+reclen]
        pos += reclen
        if not rec or rec[0:1] == b"\x1a":
            break
        p = 1
        row = []
        for name, typ, flen, fdec in fields:
            raw = rec[p:p+flen]
            p += flen
            if typ in "NF":
                s = raw.decode("latin1").strip()
                try:
                    row.append(float(s) if fdec else int(s))
                except ValueError:
                    row.append(None)
            else:
                row.append(raw.decode("latin1").rstrip("\0 ").strip())
        rows.append(row)
    return {
        "fields": {"record_count": nrec, "header_length": hdrlen, "record_length": reclen,
                   "field_count": len(fields)},
        "tables": {"records": {"columns": cols, "rows": rows}},
        "spans": [[0, hdrlen, "header"], [hdrlen, hdrlen + nrec * reclen, "records"]],
    }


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
