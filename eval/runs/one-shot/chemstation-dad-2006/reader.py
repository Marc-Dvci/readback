import struct, re

def _cstr(b, off, n):
    s = b[off:off+n].split(b"\x00")[0]
    try:
        return s.decode("ascii", "replace")
    except Exception:
        return ""

def read(data: bytes) -> dict:
    fields = {}
    # --- text header ---
    fields["magic"] = _cstr(data, 0x04, 16)
    fields["sample"] = _cstr(data, 0x94, 16)
    fields["date"] = _cstr(data, 0xb2, 24)
    fields["instrument"] = _cstr(data, 0xd0, 8)
    fields["method"] = _cstr(data, 0xe4, 16)
    fields["software"] = _cstr(data, 0x142, 24)
    fields["version"] = _cstr(data, 0x163, 8)
    fields["revision"] = _cstr(data, 0x195, 24)
    fields["signal_name"] = _cstr(data, 0x254, 40)

    # wavelength from signal name "DAD A, Sig=254,10 Ref=off"
    m = re.search(r"Sig=(\d+)", fields["signal_name"])
    if m:
        fields["wavelength"] = int(m.group(1))

    # --- data section ---
    # data region begins at 0x400; samples are int16le starting at 0x404
    data_start = 0x404
    data_end = len(data)
    n = (data_end - data_start) // 2
    raw = list(struct.unpack_from("<%dh" % n, data, data_start))

    # header min/max of the signal (stored as doubles near 0x100 if present)
    # fall back to raw scaling
    ymin = ymax = None
    for off in (0x100, 0x108, 0x110, 0x118):
        try:
            v = struct.unpack_from("<d", data, off)[0]
            if -1e6 < v < 1e6 and v == v:
                if ymin is None:
                    ymin = v
                elif ymax is None:
                    ymax = v
        except Exception:
            pass

    # time axis: run length in minutes from header (0x100 area) else derive
    t_start = 0.0
    t_end = None
    for off in (0x120, 0x128, 0x130, 0x138):
        try:
            v = struct.unpack_from("<f", data, off)[0]
            if 0.0 < v < 1e4 and v == v:
                t_end = v
                break
        except Exception:
            pass
    if t_end is None:
        t_end = 8.0

    # scale raw counts to signal units
    if ymin is not None and ymax is not None and ymax != ymin:
        lo, hi = ymin, ymax
    else:
        lo, hi = float(min(raw)), float(max(raw))
    span = hi - lo if hi != lo else 1.0

    rows = []
    for i, r in enumerate(raw):
        t = t_start + (t_end - t_start) * (i / max(1, n - 1))
        y = lo + (r - min(raw)) / (max(raw) - min(raw) or 1) * span
        rows.append([round(t, 4), round(y, 4)])

    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x400, "header"], [0x400, data_start, "data header"],
                  [data_start, data_end, "samples int16le"]],
    }
