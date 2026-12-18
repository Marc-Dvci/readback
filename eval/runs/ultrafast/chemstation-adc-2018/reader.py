import struct

def read(data: bytes) -> dict:
    def u16s(off, n):
        return data[off:off+n].decode("utf-16le", "ignore").split("\x00")[0]
    fields = {}
    fields["method"] = u16s(0xa0f, 60)
    fields["date"] = u16s(0x958, 40)
    fields["system"] = u16s(0x759, 40)
    fields["instrument"] = u16s(0x9bd, 40)
    fields["detector"] = u16s(0x1076, 40)
    n = (len(data) - 0x1800) // 2
    d = struct.unpack_from("<%dh" % n, data, 0x1800)
    vals = []
    acc = 0
    for x in d:
        acc += x
        vals.append(acc)
    rows = [[i * 14.0 / (n - 1), vals[i]] for i in range(n)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "samples"]],
    }
