import struct

def read(data: bytes) -> dict:
    def u16(off, n):
        return data[off:off+n*2].decode("utf-16le", "ignore").split("\x00")[0]
    fields = {
        "method": u16(0xa0f, 40),
        "instrument": u16(0xc12, 20),
        "date": u16(0x958, 20),
    }
    n = (0x156a8 - 0x8100) // 8
    sig = struct.unpack_from("<%dd" % n, data, 0x8100)
    rows = [[round(i * 10.0 / (n - 1), 4), v] for i, v in enumerate(sig)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x8100, 0x156a8, "signal"]],
    }
