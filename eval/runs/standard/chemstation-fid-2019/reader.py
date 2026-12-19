import struct

def read(data: bytes) -> dict:
    fields = {}
    def u16(off, n):
        return data[off:off+n*2].decode('utf-16le', 'ignore').split('\x00')[0]
    fields['method'] = u16(0xa0f, 60)
    fields['instrument'] = u16(0xc12, 40)
    fields['signal_name'] = u16(0x1076, 40)
    fields['date'] = u16(0x958, 40)

    start = struct.unpack_from(">f", data, 0x11a)[0] / 60000.0
    end = struct.unpack_from(">f", data, 0x11e)[0] / 60000.0
    scale = struct.unpack_from(">d", data, 0x127c)[0]
    fields['start_min'] = start
    fields['end_min'] = end
    fields['scale'] = scale

    n = (len(data) - 0x1800) // 8
    vals = struct.unpack_from("<%dd" % n, data, 0x1800)
    step = (end - start) / (n - 1) if n > 1 else 0.0
    rows = [[start + i*step, v*scale] for i, v in enumerate(vals)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "samples"]],
    }
