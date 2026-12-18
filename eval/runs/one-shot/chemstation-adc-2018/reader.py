import struct

def _u16(b, o):
    return struct.unpack_from("<H", b, o)[0]

def _u32(b, o):
    return struct.unpack_from("<I", b, o)[0]

def _f32(b, o):
    return struct.unpack_from("<f", b, o)[0]

def _f64(b, o):
    return struct.unpack_from("<d", b, o)[0]

def _utf16z(b, o, maxlen=256):
    end = o
    while end + 1 < len(b) and end - o < maxlen:
        if b[end] == 0 and b[end+1] == 0:
            break
        end += 2
    try:
        return b[o:end].decode("utf-16le", "replace").strip()
    except Exception:
        return ""

def read(data: bytes) -> dict:
    fields = {}
    # Header text fields (known locations)
    fields["version"] = _utf16z(data, 0x140) or data[0:4].decode("latin-1", "replace")
    fields["file_type"] = _utf16z(data, 0x15c)
    fields["system"] = _utf16z(data, 0x759)
    fields["date"] = _utf16z(data, 0x958)
    fields["instrument"] = _utf16z(data, 0x9bd)
    fields["method"] = _utf16z(data, 0xa0f)
    fields["signal_name"] = _utf16z(data, 0x1076)

    # Try to find time axis and scale in header.
    # Common ChemStation: start time, end time, interval as floats near 0x1200/0x1000.
    # We'll scan a few candidate offsets for plausible floats.
    candidates = []
    for off in range(0x1000, 0x1800, 4):
        try:
            v = _f32(data, off)
        except Exception:
            continue
        if 0.0 < v < 1e6 and abs(v) > 1e-9:
            candidates.append((off, v))
    # Heuristic: interval is small positive (e.g. 0.001-0.1), start ~0, end ~40
    interval = None
    start = None
    end = None
    for off, v in candidates:
        if 0.0001 <= v <= 0.5:
            interval = v
            break
    # fallback: derive from data length
    data_off = 0x1800
    nbytes = len(data) - data_off
    # first 4 bytes may be count
    count = None
    if nbytes >= 4:
        c = _u32(data, data_off)
        if 0 < c < 10_000_000 and c * 2 <= nbytes:
            count = c
            data_off += 4
            nbytes -= 4
    nsamp = nbytes // 2
    if count is not None:
        nsamp = min(nsamp, count)

    # Decode delta-encoded 16-bit signed samples
    raw = list(struct.unpack_from("<%dh" % nsamp, data, data_off))
    vals = []
    acc = 0
    for i, d in enumerate(raw):
        if i == 0:
            acc = d
        else:
            acc += d
        vals.append(acc)

    # Scale: try to find a scale factor in header; default 0.01
    scale = 0.01
    # look for a float near 0x1a0 or 0x1200 that is a small positive scale
    for off in (0x1a0, 0x1a4, 0x1200, 0x1204, 0x1000, 0x1004):
        if off + 4 <= len(data):
            v = _f32(data, off)
            if 0.0001 <= v <= 10.0:
                scale = v
                break
    # If values look too large/small, adjust
    if vals:
        med = sorted(vals)[len(vals)//2]
        if abs(med) > 1e6:
            scale = 0.001
        elif abs(med) < 10:
            scale = 1.0

    if interval is None:
        interval = 0.01
    if start is None:
        start = 0.0

    rows = []
    for i, v in enumerate(vals):
        t = start + i * interval
        rows.append([round(t, 6), round(v * scale, 6)])

    fields["n_points"] = len(vals)
    fields["interval_min"] = interval
    fields["scale"] = scale

    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "delta-encoded samples"]],
    }
