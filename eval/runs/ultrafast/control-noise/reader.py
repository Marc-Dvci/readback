import struct

def read(data: bytes) -> dict:
    fields = {}
    try:
        fields["wavelength"] = round(struct.unpack_from(">d", data, 0x7c6)[0])
    except Exception:
        pass
    n = len(data) // 2
    vals = struct.unpack_from(">%dh" % n, data, 0)
    acc = 0
    rows = []
    step = 10.0 / (n - 1) if n > 1 else 0.0
    for i, v in enumerate(vals):
        acc += v
        rows.append([round(i * step, 3), round(acc / 1000.0, 3)])
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, len(data), "data"]],
    }
