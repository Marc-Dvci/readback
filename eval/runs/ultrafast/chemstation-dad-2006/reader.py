import struct, re

def read(data: bytes) -> dict:
    def txt(off):
        e = data.index(b'\x00', off)
        return data[off:e].decode('latin1')
    method = txt(0xe5)
    date = txt(0xb3)
    m = data.find(b'Sig=')
    wl = None
    if m >= 0:
        mm = re.match(rb'Sig=(\d+)', data[m:m+20])
        if mm: wl = int(mm.group(1))
    a = struct.unpack_from(">d", data, 0x284)[0]
    start = struct.unpack_from(">i", data, 0x11a)[0] / 60000.0
    end = struct.unpack_from(">i", data, 0x11e)[0] / 60000.0
    off = 0x400; vals = []; prev = 0
    while off + 2 <= len(data):
        tag = data[off]; cnt = data[off+1]
        if tag != 0x10: break
        off += 2
        for _ in range(cnt):
            if off + 2 > len(data): break
            s = struct.unpack_from(">h", data, off)[0]; off += 2
            if s == -32768:
                prev = struct.unpack_from(">i", data, off)[0]; off += 4
            else:
                prev += s
            vals.append(prev)
    n = len(vals)
    step = (end - start) / (n - 1) if n > 1 else 0
    rows = [[start + i*step, v*a] for i, v in enumerate(vals)]
    return {
        "fields": {"method": method, "date": date, "wavelength": wl,
                   "start_min": start, "end_min": end, "scale": a},
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x208, "header"], [0x400, off, "delta samples"]],
    }
