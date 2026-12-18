import struct

def read(data: bytes) -> dict:
    def u16(off, n):
        return data[off:off+n].decode("utf-16le", "replace").split("\x00")[0]
    fields = {"method": u16(0xa0f, 80), "instrument": u16(0xc12, 40)}
    pairs = []
    off = 0x8100
    n = (len(data) - off) // 16
    for i in range(n):
        a, b = struct.unpack_from("<dd", data, off + 16*i)
        pairs.append((b, a))
    pairs.sort(key=lambda p: p[0])
    rows = [[t/60000.0, s] for t, s in pairs]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x8100, len(data), "signal"]],
    }
