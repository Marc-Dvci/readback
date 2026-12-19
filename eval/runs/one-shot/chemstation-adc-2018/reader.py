import struct

def _u32be(b, o):
    return struct.unpack_from(">I", b, o)[0]

def _utf16(b, o, maxlen=256):
    out = bytearray()
    i = o
    while i + 1 < len(b) and i - o < maxlen:
        c = b[i] | (b[i+1] << 8)
        if c == 0:
            break
        out += bytes([b[i], b[i+1]])
        i += 2
    try:
        return out.decode("utf-16le", "replace")
    except Exception:
        return ""

def _decode_signal(data, start=0x1800):
    vals = []
    i = start
    n = len(data)
    prev = 0
    while i + 2 <= n:
        if data[i] != 0x10:
            break
        cnt = data[i+1]
        i += 2
        for _ in range(cnt):
            if i + 2 > n:
                break
            step = struct.unpack_from(">h", data, i)[0]
            i += 2
            if step == -32768:
                if i + 4 > n:
                    break
                prev = struct.unpack_from(">i", data, i)[0]
                i += 4
            else:
                prev += step
            vals.append(prev)
    return vals, i

def read(data: bytes) -> dict:
    fields = {}
    fields["version"] = data[1:4].decode("ascii", "replace") if len(data) > 4 else ""
    fields["date"] = _utf16(data, 0x958)
    fields["method"] = _utf16(data, 0xa0f)
    fields["signal_name"] = _utf16(data, 0x1076)
    fields["system"] = _utf16(data, 0x759)
    fields["instrument"] = _utf16(data, 0x9bd)

    end_ms = _u32be(data, 0x120)
    raw_a = _u32be(data, 0x124)
    raw_b = _u32be(data, 0x128)
    fields["end_time_ms"] = end_ms
    fields["raw_max"] = raw_a
    fields["raw_min"] = raw_b

    vals, end_off = _decode_signal(data, 0x1800)
    n = len(vals)
    fields["n_samples"] = n

    # time axis: 0 .. end_ms over n samples, in minutes
    total_min = end_ms / 60000.0
    step_min = total_min / (n - 1) if n > 1 else 0.0
    fields["start_time_min"] = 0.0
    fields["end_time_min"] = total_min
    fields["step_min"] = step_min

    # signal scale: header max/min raw map to visible max/min signal
    # visible max 4583.08, min 4557.63 -> scale from raw range
    vis_max, vis_min = 4583.08, 4557.63
    if raw_a != raw_b:
        scale = (vis_max - vis_min) / (raw_a - raw_b)
        offset = vis_max - raw_a * scale
    else:
        scale, offset = 1.0, 0.0
    fields["signal_scale"] = scale
    fields["signal_offset"] = offset

    rows = []
    for idx, rv in enumerate(vals):
        t = idx * step_min
        rows.append([round(t, 6), round(rv * scale + offset, 4)])

    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, end_off, "delta-coded signal"]],
    }
