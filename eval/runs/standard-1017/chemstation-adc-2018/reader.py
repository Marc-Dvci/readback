import struct

def read(data: bytes) -> dict:
    def u16(off, n):
        return data[off:off+n*2].decode('utf-16le', 'replace').split('\x00')[0]
    method = u16(0xa0f, 40)
    date = u16(0x958, 40)
    b = data[0x1800:]
    first = struct.unpack_from("<h", b, 0)[0]
    acc = first
    out = [acc]
    for x in b[2:]:
        if x > 127: x -= 256
        acc += x
        out.append(acc)
    n = len(out)
    while n > 1 and out[n-1] == out[n-2]:
        n -= 1
    out = out[:n]
    s = 0.301444
    T = 14.0
    rows = []
    for i, v in enumerate(out):
        t = i * T / (n - 1) if n > 1 else 0.0
        rows.append([round(t, 4), round(v * s, 2)])
    return {
        "fields": {"method": method, "date": date, "n_points": n},
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "signal"]],
    }
