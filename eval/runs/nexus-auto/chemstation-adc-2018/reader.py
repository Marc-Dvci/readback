import struct

def read(data: bytes) -> dict:
    def txt(off, n):
        return data[off:off+n].decode("utf-16le", "ignore").split("\x00")[0]

    fields = {
        "method": txt(0xa0f, 64),
        "date": txt(0x958, 40),
        "instrument": txt(0x9bd, 40),
        "signal_name": txt(0x1076, 40),
    }
    # 8-bit deltas from 0x1800, cumulative
    raw = data[0x1800:]
    vals = []
    acc = 0
    for b in raw:
        d = b - 256 if b > 127 else b
        acc += d
        vals.append(acc)
    n = len(vals)
    step = 14.0 / max(n - 1, 1)
    rows = [[i * step, v] for i, v in enumerate(vals)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "samples"]],
    }
