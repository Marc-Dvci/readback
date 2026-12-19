import struct

def read(data: bytes) -> dict:
    fields = {}
    def u16(off, n):
        return data[off:off+n*2].decode("utf-16le", "replace").rstrip("\x00")
    fields["method"] = u16(0xa0f, 40)
    fields["date"] = u16(0x958, 30)
    fields["system"] = u16(0x759, 20)
    fields["instrument"] = u16(0x9bd, 20)
    fields["channel"] = u16(0x1076, 20)
    t0 = struct.unpack_from(">i", data, 0x11a)[0] / 60000.0
    t1 = struct.unpack_from(">i", data, 0x11e)[0] / 60000.0
    fields["start_min"] = t0
    fields["end_min"] = t1
    scale = struct.unpack_from(">d", data, 0x127c)[0]
    fields["scale"] = scale
    off = 0x1800
    vals = []
    prev = 0
    while off + 2 <= len(data) and data[off] == 0x10:
        cnt = data[off + 1]
        off += 2
        for _ in range(cnt):
            if off + 2 > len(data):
                break
            step = struct.unpack_from(">h", data, off)[0]
            off += 2
            if step == -32768:
                v = struct.unpack_from(">i", data, off)[0]
                off += 4
            else:
                v = prev + step
            vals.append(v)
            prev = v
    n = len(vals)
    rows = []
    for i, v in enumerate(vals):
        x = t0 + i * (t1 - t0) / (n - 1) if n > 1 else t0
        rows.append([round(x, 4), round(v * scale, 2)])
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x1800, "meta"], [0x1800, len(data), "delta_samples"]],
    }
