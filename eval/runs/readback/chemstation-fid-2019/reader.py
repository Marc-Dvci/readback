import struct

def read(data: bytes) -> dict:
    fields = {}
    def u16(off, n):
        return data[off:off+n*2].decode('utf-16le', 'replace').split('\x00')[0]
    fields["method"] = u16(0xa0f, 60)
    fields["instrument"] = u16(0xc12, 40)
    fields["date"] = u16(0x958, 30)
    fields["signal_name"] = u16(0x1076, 30)

    start_t = struct.unpack_from(">f", data, 0x11a)[0] / 60000.0
    end_t = struct.unpack_from(">f", data, 0x11e)[0] / 60000.0
    scale = struct.unpack_from(">d", data, 0x127c)[0]
    fields["start_min"] = start_t
    fields["end_min"] = end_t
    fields["scale"] = scale

    start = 0x1800
    n = (len(data) - start) // 8
    vals = [struct.unpack_from("<d", data, start + 8*i)[0] for i in range(n)]
    fields["n_samples"] = n

    step = (end_t - start_t) / (n - 1) if n > 1 else 0.0
    rows = [[start_t + i*step, vals[i]*scale] for i in range(n)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "signal f8le"]],
    }
