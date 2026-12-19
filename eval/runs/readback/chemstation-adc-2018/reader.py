import struct

def read(data: bytes) -> dict:
    max_raw = struct.unpack_from(">i", data, 0x122)[0]
    min_raw = struct.unpack_from(">i", data, 0x126)[0]
    t_start = struct.unpack_from(">i", data, 0x11a)[0] / 60000.0
    t_end = struct.unpack_from(">i", data, 0x11e)[0] / 60000.0
    scale = struct.unpack_from(">d", data, 0x127c)[0]
    pos = 0x1800; prev = 0; vals = []
    while pos + 2 <= len(data):
        cnt = data[pos+1]; pos += 2
        for _ in range(cnt):
            if pos + 2 > len(data): break
            s = struct.unpack_from(">h", data, pos)[0]; pos += 2
            if s == -32768:
                prev = struct.unpack_from(">i", data, pos)[0]; pos += 4
            else:
                prev += s
            vals.append(prev)
    n = len(vals)
    rows = []
    for i in range(n):
        x = t_start + i*(t_end-t_start)/(n-1)
        rows.append([x, vals[i]*scale])
    method = data[0xa0f:0xa0f+50].decode("utf-16le","ignore").split("\x00")[0]
    date = data[0x958:0x958+40].decode("utf-16le","ignore").split("\x00")[0]
    return {"fields":{"method":method,"date":date,"max_raw":max_raw,"min_raw":min_raw,"scale":scale},
            "tables":{"signal":{"columns":["time_min","value"],"rows":rows}},
            "spans":[[0,0x1800,"header"],[0x1800,pos,"delta"]]}
