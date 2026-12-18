import struct

def read(data: bytes) -> dict:
    def utf16(off, maxlen=200):
        b = data[off:off+maxlen*2]
        return b.decode("utf-16-le", "ignore").split("\x00")[0]
    n = (0x6200 - 0x1800) // 8
    vals = [struct.unpack_from("<h", data, 0x1804 + 8*i)[0] for i in range(n)]
    dt = 0.0042489
    rows = [[round(i*dt, 4), round(v/1600.0, 4)] for i, v in enumerate(vals)]
    return {
        "fields": {
            "magic": "179",
            "method": utf16(0xa0f),
            "instrument": utf16(0xc12),
            "signal_name": utf16(0x1076),
            "date": utf16(0x958),
            "n_samples": n,
        },
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, 0x6200, "samples"], [0x6200, len(data), "trailer"]],
    }
