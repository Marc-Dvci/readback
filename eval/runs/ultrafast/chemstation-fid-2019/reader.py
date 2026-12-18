import struct

def read(data: bytes) -> dict:
    def u16(off):
        s = data[off:off+400]
        try:
            return s.decode("utf-16le").split("\x00")[0]
        except Exception:
            return ""
    method = u16(0xa0f)
    instrument = u16(0xc12)
    n = (0x156a8 - 0x8100) // 8
    raw = struct.unpack_from("<%dd" % n, data, 0x8100)
    # scale factor stored in header near 0x110
    sc = struct.unpack_from("<d", data, 0x110)[0]
    # time step: derive from header doubles
    step = struct.unpack_from("<d", data, 0x120)[0]
    rows = []
    for i, v in enumerate(raw):
        rows.append([round(i * step, 6), round(v * sc, 3)])
    return {
        "fields": {"method": method, "instrument": instrument,
                   "scale": sc, "time_step_min": step},
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0xa0f, 0xa0f+80, "method"], [0xc12, 0xc12+40, "instrument"],
                  [0x8100, 0x156a8, "signal"]],
    }
