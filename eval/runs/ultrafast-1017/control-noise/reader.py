import struct

def read(data: bytes) -> dict:
    fields = {}
    if len(data) >= 0x7ce:
        fields["wavelength"] = round(struct.unpack_from(">d", data, 0x7c6)[0])
    n = len(data) // 2
    vals = struct.unpack_from(">%dh" % n, data, 0)
    step = 0.00355
    s = -0.000294
    rows = [[round(i * step, 3), round(v * s, 3)] for i, v in enumerate(vals)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0x7c6, 0x7ce, "wavelength_f8be"]],
    }
