import struct

def read(data: bytes) -> dict:
    vals = []
    off = 0x1800
    while off + 8 <= len(data):
        vals.append(struct.unpack_from("<d", data, off)[0])
        off += 8
    n = len(vals)
    start = struct.unpack_from(">f", data, 0x11a)[0] / 60000.0
    end = struct.unpack_from(">f", data, 0x11e)[0] / 60000.0
    step = (end - start) / (n - 1) if n > 1 else 0.0
    scale = struct.unpack_from(">d", data, 0x127c)[0]
    rows = [[start + i * step, vals[i] * scale] for i in range(n)]
    method = data[0xa0f:0xa0f+80].decode("utf-16le", "ignore").split("\x00")[0]
    instr = data[0xc12:0xc12+40].decode("utf-16le", "ignore").split("\x00")[0]
    return {
        "fields": {"method": method, "instrument": instr, "start_min": start, "end_min": end, "n": n, "scale": scale},
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "samples"]],
    }
