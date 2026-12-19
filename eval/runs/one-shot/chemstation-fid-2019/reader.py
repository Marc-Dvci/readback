import struct

def read(data: bytes) -> dict:
    fields = {}
    tables = {}
    spans = []

    def u16(o):
        return struct.unpack_from("<H", data, o)[0]
    def u32(o):
        return struct.unpack_from("<I", data, o)[0]
    def f32(o):
        return struct.unpack_from("<f", data, o)[0]
    def f64(o):
        return struct.unpack_from("<d", data, o)[0]

    def utf16(o, n):
        raw = data[o:o + n]
        try:
            return raw.decode("utf-16le", "ignore").split("\x00")[0]
        except Exception:
            return ""

    # Header text fields (UTF-16LE)
    fields["method"] = utf16(0xa0f, 0x80)
    fields["instrument"] = utf16(0xc12, 0x40)
    fields["signal_name"] = utf16(0x1076, 0x40)
    fields["date"] = utf16(0x958, 0x40)
    fields["sample"] = utf16(0x9bd, 0x20)
    spans.append([0, 0x1800, "header"])

    # Try to read start time / interval / count from header doubles
    # Common ChemStation layout: start at 0x11a, end at 0x122, interval at 0x12a
    start = None
    interval = None
    for so in (0x11a, 0x118, 0x11e, 0x122):
        try:
            v = f64(so)
            if 0.0 <= v < 1000.0:
                start = v
                break
        except Exception:
            pass
    for io in (0x12a, 0x132, 0x122, 0x12e):
        try:
            v = f64(io)
            if 0.0 < v < 1.0:
                interval = v
                break
        except Exception:
            pass

    # Signal block: float32 values in 0x7c00-0x8100
    sig = []
    o = 0x7c00
    while o + 4 <= 0x8100:
        sig.append(f32(o))
        o += 4
    spans.append([0x7c00, 0x8100, "signal_f32"])

    # Main double block from 0x1800 to end
    dbl = []
    o = 0x1800
    while o + 8 <= len(data):
        dbl.append(f64(o))
        o += 8
    spans.append([0x1800, len(data), "doubles"])

    # Build time axis: prefer header start/interval, else derive from doubles
    n = len(sig)
    if start is None:
        start = 0.0
    if interval is None:
        interval = 0.001  # minutes fallback

    rows = []
    for i, v in enumerate(sig):
        t = start + i * interval
        rows.append([round(t, 6), v])
    tables["signal"] = {"columns": ["time_min", "value"], "rows": rows}

    fields["start_min"] = start
    fields["interval_min"] = interval
    fields["n_signal"] = n
    fields["n_doubles"] = len(dbl)

    return {"fields": fields, "tables": tables, "spans": spans}
