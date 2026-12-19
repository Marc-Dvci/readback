import struct, re

def read(data: bytes) -> dict:
    fields = {}
    def cstr(off):
        end = data.find(b"\x00", off)
        if end < 0: end = off + 64
        return data[off:end].decode("latin-1", "replace")
    fields["method"] = cstr(0xe5)
    fields["date"] = cstr(0xb3)
    fields["sample"] = cstr(0x95)
    fields["instrument"] = cstr(0xd1)
    fields["software"] = cstr(0x143)
    fields["version"] = cstr(0x164)
    fields["rev"] = cstr(0x196)
    fields["signal"] = cstr(0x255)
    m = re.search(r"Sig=(\d+)", fields["signal"])
    if m: fields["wavelength"] = int(m.group(1))

    start = struct.unpack_from(">i", data, 0x11a)[0] / 60000.0
    end = struct.unpack_from(">i", data, 0x11e)[0] / 60000.0
    scale = struct.unpack_from(">d", data, 0x284)[0]
    fields["start_min"] = start
    fields["end_min"] = end
    fields["scale"] = scale

    pos = 0x400; vals = []
    while pos < len(data) - 1 and data[pos] == 0x10:
        cnt = data[pos+1]; pos += 2
        for _ in range(cnt):
            if pos + 2 > len(data): break
            s = struct.unpack_from(">h", data, pos)[0]; pos += 2
            if s == -32768:
                vals.append(struct.unpack_from(">i", data, pos)[0]); pos += 4
            else:
                vals.append((vals[-1] if vals else 0) + s)

    n = len(vals)
    step = (end - start) / (n - 1) if n > 1 else 0
    rows = [[start + i * step, v * scale] for i, v in enumerate(vals)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x300, "header"], [0x400, pos, "delta samples"]],
    }
