"""Reader for files like 100.dat, written by Readback with deepseek-v4p1-flash-1017-ultrafast on 2026-12-18.

Verified: it reproduces 4 of 4 values the user could still see.
Standard library only. Usage: python reader.py FILE [FILE ...] --out DIR
Writes one CSV per table and the header fields as JSON for each file.
"""

import struct

def read(data: bytes) -> dict:
    n = len(data)//3
    def p12(b): return ((b[1]&0x0f)<<8)|b[0], ((b[1]&0xf0)<<4)|b[2]
    rows=[]
    for i in range(n):
        a,c = p12(data[i*3:i*3+3])
        t = i/360.0
        rows.append([round(t,6), round((a-1024)*0.005,4), round((c-1024)*0.005,4)])
    return {
        "fields": {"sample_rate_hz":360.0,"n_samples":n,"n_leads":2,
                   "lead1":"MLII","lead2":"V","scale_mv_per_count":0.005,
                   "zero_count":1024,"duration_s":n/360.0},
        "tables": {"ecg":{"columns":["time_s","mlii_mv","lead2_mv"],"rows":rows}},
        "spans":[[0,n*3,"packed12 2-lead samples"]],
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
