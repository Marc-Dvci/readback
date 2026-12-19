import struct

def read(data: bytes) -> dict:
    fields = {}
    try:
        fields["wavelength"] = struct.unpack_from(">d", data, 0x7c6)[0]
    except Exception:
        pass
    rows = []
    n = len(data) // 8
    for i in range(n):
        v = struct.unpack_from(">d", data, i*8)[0]
        rows.append([i, v])
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["index", "value"], "rows": rows}},
        "spans": [[0, len(data), "data"]],
    }
