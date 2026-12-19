import struct

def read(data: bytes) -> dict:
    def u16(off, n):
        return data[off:off+n*2].decode('utf-16le', 'replace').rstrip('\x00')
    method = u16(0xa0f, 24)
    date = u16(0x958, 19)
    scale = struct.unpack_from(">d", data, 0x127c)[0]
    vals = []
    pos = 0x1800
    prev = 0
    while pos < len(data) - 2:
        if data[pos] == 0x10:
            cnt = data[pos+1]; pos += 2
            for _ in range(cnt):
                if pos + 2 > len(data): break
                step = struct.unpack_from(">h", data, pos)[0]; pos += 2
                if step == -32768:
                    prev = struct.unpack_from(">i", data, pos)[0]; pos += 4
                else:
                    prev += step
                vals.append(prev)
        else:
            break
    start = struct.unpack_from(">i", data, 0x11a)[0] / 60000.0
    end = struct.unpack_from(">i", data, 0x11e)[0] / 60000.0
    n = len(vals)
    step = (end - start) / (n - 1) if n > 1 else 0.0
    rows = [[start + i * step, r * scale] for i, r in enumerate(vals)]
    return {
        "fields": {"method": method, "date": date, "start_min": start, "end_min": end, "scale": scale},
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x1800, len(data), "delta-coded samples"]],
    }
