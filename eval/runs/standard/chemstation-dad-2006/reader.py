import struct

def read(data: bytes) -> dict:
    def txt(off, n):
        return data[off:off+n].split(b'\x00')[0].decode('latin1')
    fields = {
        'method': txt(0xe5, 11),
        'date': txt(0xb3, 20),
        'wavelength': struct.unpack_from('<h', data, 0x60f)[0],
    }
    start = struct.unpack_from(">i", data, 0x11a)[0] / 60000.0
    end = struct.unpack_from(">i", data, 0x11e)[0] / 60000.0
    scale = struct.unpack_from(">d", data, 0x284)[0]
    pos = 0x400
    vals = []
    while pos + 2 <= len(data):
        cnt = data[pos+1]; pos += 2
        for i in range(cnt):
            if pos+2 > len(data): break
            step = struct.unpack_from(">h", data, pos)[0]; pos += 2
            if step == -32768:
                v = struct.unpack_from(">i", data, pos)[0]; pos += 4
                vals.append(v)
            else:
                vals.append((vals[-1] if vals else 0) + step)
    n = len(vals)
    rows = []
    for i, v in enumerate(vals):
        t = start + i * (end - start) / (n - 1) if n > 1 else start
        rows.append([t, v * scale])
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x400, "header"], [0x400, len(data), "delta samples"]],
    }
