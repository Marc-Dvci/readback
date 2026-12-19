import struct

def read(data: bytes) -> dict:
    fields = {}
    def u16(off, n):
        return data[off:off+n*2].decode("utf-16le", "replace").rstrip("\x00")
    fields["method"] = u16(0xa0f, 37)
    fields["instrument"] = u16(0xc12, 19)
    fields["date"] = u16(0x958, 19)
    fields["signal_name"] = u16(0x1076, 20)
    fields["file_type"] = u16(0x15c, 12)

    # one f8le signal array from 0x1800 to end of file
    n = (len(data) - 0x1800) // 8
    v = struct.unpack_from("<%dd" % n, data, 0x1800)
    base = v[0]
    rows = []
    for i, val in enumerate(v):
        rows.append([i, val - base])

    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x1800, len(data), "signal"]],
    }
