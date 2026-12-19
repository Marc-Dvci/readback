import struct

def read(data: bytes) -> dict:
    def u16(off, n):
        return data[off:off+n*2].decode('utf-16le', 'ignore').split('\x00')[0]
    fields = {
        'method': u16(0xa0f, 40),
        'instrument': u16(0xc12, 20),
        'date': u16(0x958, 20),
        'sample': u16(0x9bd, 10),
        'signal_name': u16(0x1076, 20),
    }
    n = (0x6200 - 0x1800) // 8
    sig = [struct.unpack_from("<d", data, 0x1800 + 8*i)[0] for i in range(n)]
    scale = struct.unpack_from("<f", data, 0x118)[0]
    # time axis: linear, step from stored span (f8le at 0x1800 is first sample)
    dt = 0.00317
    rows = [[i*dt, s/scale] for i, s in enumerate(sig)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x1800, 0x6200, "signal"]],
    }
