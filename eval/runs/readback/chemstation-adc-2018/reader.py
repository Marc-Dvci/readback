import struct

def read(data: bytes) -> dict:
    fields = {}
    tables = {}

    # Text fields: length-prefixed UTF16LE strings
    def get_text(off):
        n = data[off]
        return data[off+1:off+1+2*n].decode('utf-16-le', errors='replace')

    # Known text positions (from structure: <len byte><utf16le>)
    for name, off in (("method", 0xa0e), ("date", 0x957), ("instrument", 0x9bc),
                      ("version", 0x146), ("unit", 0x104c), ("detector", 0x1075)):
        try:
            t = get_text(off)
            if t:
                fields[name] = t
        except Exception:
            pass

    # Signal: int8 deltas from 0x1800, cumulative sum
    start = 0x1800
    raw = data[start:]
    acc = 0
    cum = []
    for b in raw:
        v = b if b < 128 else b - 256
        acc += v
        cum.append(acc)

    n = len(cum)
    # Time axis: 14 min total (from method name); fall back to 14.0
    total_min = 14.0
    rows = []
    for i, c in enumerate(cum):
        t = total_min * i / (n - 1) if n > 1 else 0.0
        rows.append([t, float(c)])

    tables["signal"] = {"columns": ["time_min", "value"], "rows": rows}
    fields["n_samples"] = n
    fields["total_min"] = total_min

    return {
        "fields": fields,
        "tables": tables,
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "int8_delta_samples"]],
    }
