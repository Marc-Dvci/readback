"""Reader for files like brown.D_dad1A.ch, written by Readback with deepseek-v4p1-flash-1017-ultrafast on 2026-12-19.

Verified: it reproduces 6 of 6 values the user could still see.
Standard library only. Usage: python reader.py FILE [FILE ...] --out DIR
Writes one CSV per table and the header fields as JSON for each file.
"""

import struct

def read(data: bytes) -> dict:
    fields = {}
    def cstr(off, maxlen=64):
        end = data.find(b'\x00', off)
        if end < 0: end = off + maxlen
        return data[off:end].decode('latin-1', 'replace')
    fields['method'] = cstr(0xe5)
    fields['date'] = cstr(0xb3)
    fields['wavelength'] = struct.unpack_from(">H", data, 0x60f)[0]
    fields['instrument'] = cstr(0x143)
    fields['software'] = cstr(0x164)
    fields['signal_desc'] = cstr(0x255)

    pos = 0x400
    vals = []
    while pos < len(data) - 1:
        if data[pos] != 0x10:
            pos += 1
            continue
        cnt = data[pos+1]; pos += 2
        for _ in range(cnt):
            if pos + 2 > len(data): break
            s = struct.unpack_from(">h", data, pos)[0]; pos += 2
            if s == -32768:
                v = struct.unpack_from(">i", data, pos)[0]; pos += 4
                vals.append(v)
            else:
                vals.append((vals[-1] if vals else 0) + s)

    yscale = 2.0 ** -21 * (struct.unpack_from(">H", data, 0x214)[0] / 10.0)
    start = struct.unpack_from(">i", data, 0x11a)[0] / 60000.0
    end = struct.unpack_from(">i", data, 0x11e)[0] / 60000.0
    n = len(vals)
    step = (end - start) / (n - 1) if n > 1 else 0.0
    rows = []
    for i, v in enumerate(vals):
        rows.append([round(start + i*step, 6), round(v*yscale, 6)])

    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x400, "header"], [0x400, pos, "delta-coded signal"]],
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
