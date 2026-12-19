import struct

def read(data: bytes) -> dict:
    n = len(data)
    fields = {}
    try:
        fields["wavelength"] = round(struct.unpack_from(">d", data, 0x7c6)[0])
    except Exception:
        pass
    vals = []
    off = 6
    while off + 8 <= n:
        vals.append(struct.unpack_from(">d", data, off)[0])
        off += 8
    rows = [[i, v] for i, v in enumerate(vals)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["index", "value"], "rows": rows}},
        "spans": [[0, n, "data"]],
    }
