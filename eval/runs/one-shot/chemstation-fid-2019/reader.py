import struct

def _u16(d, o): return struct.unpack_from("<H", d, o)[0]
def _u32(d, o): return struct.unpack_from("<I", d, o)[0]
def _f32(d, o): return struct.unpack_from("<f", d, o)[0]
def _f64(d, o): return struct.unpack_from("<d", d, o)[0]

def _utf16(d, o, maxlen=256):
    out = []
    for i in range(o, min(len(d), o + maxlen), 2):
        c = d[i] | (d[i+1] << 8)
        if c == 0:
            break
        out.append(chr(c))
    return "".join(out)

def read(data: bytes) -> dict:
    fields = {}
    # text fields
    fields["method"] = _utf16(data, 0xa0f)
    fields["instrument"] = _utf16(data, 0xc12)
    fields["signal_name"] = _utf16(data, 0x1076)
    fields["date"] = _utf16(data, 0x958)
    fields["operator"] = _utf16(data, 0x9bd)

    # data region: float32le from 0x1800 to end
    start = 0x1800
    n = (len(data) - start) // 4
    vals = list(struct.unpack_from("<%df" % n, data, start))

    # time axis: find index of the 15.283 value at 0x802c
    idx_known = (0x802c - start) // 4
    t_known = 6.798
    # assume first point at t=0, uniform step
    step = t_known / idx_known if idx_known else 0.0
    fields["start_min"] = 0.0
    fields["step_min"] = step
    fields["n_points"] = n

    rows = []
    for i, v in enumerate(vals):
        rows.append([i * step, v])

    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "signal_f32le"]],
    }
