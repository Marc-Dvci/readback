import struct

def read(data: bytes) -> dict:
    def u16(off, n):
        return data[off:off+n].decode('utf-16le', errors='replace').rstrip('\x00')
    method = u16(0xa0f, 44)
    date = u16(0x958, 40)
    start = 0x1800
    b = data[start:]
    i8 = [x if x < 128 else x - 256 for x in b]
    acc = []
    a = 0
    for v in i8:
        a += v
        acc.append(a)
    n = len(acc)
    first_abs = struct.unpack_from(">h", data, start)[0]
    offset = first_abs + 409.5
    T = 14.5
    rows = []
    for i in range(n):
        t = i / n * T
        sig = acc[i] / 128.0 + offset
        rows.append([round(t, 4), round(sig, 2)])
    return {
        "fields": {"method": method, "date": date, "total_min": T},
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "int8 deltas"]],
    }
