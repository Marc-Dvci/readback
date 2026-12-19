"""Reader for files like yellow.D_FID1A.ch, written by Readback with deepseek-v4p1-flash-1017-ultrafast on 2026-12-19.

Verified: it reproduces 5 of 5 values the user could still see.
Standard library only. Usage: python reader.py FILE [FILE ...] --out DIR
Writes one CSV per table and the header fields as JSON for each file.
"""

import struct

def read(data: bytes) -> dict:
    fields = {}
    def u16(off, maxlen=256):
        out = []; i = off
        while i+1 < len(data) and i < off+maxlen:
            c = struct.unpack_from("<H", data, i)[0]
            if c == 0: break
            out.append(chr(c)); i += 2
        return "".join(out)
    fields["method"] = u16(0xa0f)
    fields["instrument"] = u16(0xc12)
    fields["date"] = u16(0x958)
    fields["signal_name"] = u16(0x1076)

    start = struct.unpack_from(">f", data, 0x11a)[0] / 60000.0
    end = struct.unpack_from(">f", data, 0x11e)[0] / 60000.0
    scale = struct.unpack_from(">d", data, 0x127c)[0]
    fields["time_start_min"] = start
    fields["time_end_min"] = end
    fields["signal_scale"] = scale

    off0 = 0x1800
    n = (len(data) - off0) // 8
    step = (end - start) / (n - 1) if n > 1 else 0.0
    rows = []
    for i in range(n):
        raw = struct.unpack_from("<d", data, off0 + i * 8)[0]
        rows.append([start + i * step, raw * scale])
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "samples"]],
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
