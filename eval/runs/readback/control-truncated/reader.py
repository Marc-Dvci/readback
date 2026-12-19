import struct

def read(data: bytes) -> dict:
    def u16(off, n):
        return data[off:off+n*2].decode("utf-16le", "ignore").split("\x00")[0]
    fields = {
        "method": u16(0xa0f, 40),
        "instrument": u16(0xc12, 20),
        "signal_name": u16(0x1076, 12),
    }
    m = (len(data) - 0x6200) // 8
    sig = [struct.unpack_from("<f", data, 0x6204 + i*8)[0] for i in range(m)]
    start = struct.unpack_from("<d", data, 0x1800)[0] / 21200.0
    step = 0.00839
    rows = [[start + i*step, sig[i]] for i in range(m)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x1800, 0x6200, "time"], [0x6200, len(data), "signal"]],
    }
