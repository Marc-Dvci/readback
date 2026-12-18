import struct

def read(data: bytes) -> dict:
    base = 0x8100
    n = (len(data) - base) // 16
    sa = struct.unpack_from("<i", data, 0x11c)[0] / 2**31
    oa = struct.unpack_from(">i", data, 0x1dbc)[0] / struct.unpack_from(">i", data, 0x1b02)[0]
    sb = struct.unpack_from(">i", data, 0x3682)[0] / struct.unpack_from(">h", data, 0xa12)[0]
    ob = struct.unpack_from(">d", data, 0x3e54)[0] * struct.unpack_from(">i", data, 0x28d4)[0]
    sc = struct.unpack_from(">i", data, 0x13c)[0] / 2.0**16
    oc = struct.unpack_from("<f", data, 0x1884)[0] * struct.unpack_from("<h", data, 0x3184)[0]
    off = struct.unpack_from("<h", data, 0x1e74)[0] / struct.unpack_from(">h", data, 0x3bf4)[0]
    fac = struct.unpack_from(">h", data, 0x1b84)[0] / struct.unpack_from(">h", data, 0x2014)[0]
    rows = []
    for i in range(n):
        raw = struct.unpack_from("<d", data, base + i * 16)[0]
        rows.append([i * 0.001, fac * (sc * (sb * (raw * sa + oa) + ob + oc + off))])
    def txt(o):
        out = []
        for j in range(o, len(data) - 1, 2):
            c = data[j:j+2]
            if c == b'\x00\x00':
                break
            out.append(c.decode('utf-16le', 'replace'))
        return ''.join(out)
    return {
        "fields": {"method": txt(0xa0f), "instrument": txt(0xc12), "n_points": n},
        "tables": {"signal": {"columns": ["time_min", "signal"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x8100, len(data), "samples"]],
    }
