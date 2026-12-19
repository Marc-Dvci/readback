import struct

def _cstr(b, off, n):
    raw = b[off:off+n]
    z = raw.find(b"\x00")
    if z >= 0:
        raw = raw[:z]
    return raw.decode("latin-1", "replace").strip()

def _decode_signal(data):
    vals = []
    pos = 0x400
    end = len(data)
    prev = 0
    while pos < end:
        if data[pos] != 0x10:
            break
        if pos + 1 >= end:
            break
        count = data[pos + 1]
        pos += 2
        for _ in range(count):
            if pos + 2 > end:
                break
            step = struct.unpack_from(">h", data, pos)[0]
            pos += 2
            if step == -32768:
                if pos + 4 > end:
                    break
                prev = struct.unpack_from(">i", data, pos)[0]
                pos += 4
            else:
                prev += step
            vals.append(prev)
    return vals

def read(data: bytes) -> dict:
    fields = {}
    fields["method"] = _cstr(data, 0xe5, 20)
    fields["date"] = _cstr(data, 0xb3, 20)
    fields["sample"] = _cstr(data, 0x95, 20)
    fields["instrument"] = _cstr(data, 0xd1, 10)
    fields["software"] = _cstr(data, 0x143, 20)
    fields["version"] = _cstr(data, 0x164, 10)
    fields["revision"] = _cstr(data, 0x196, 24)
    fields["signal_desc"] = _cstr(data, 0x255, 40)

    # wavelength: 254 stored as int16le at 0x60f
    fields["wavelength"] = struct.unpack_from("<h", data, 0x60f)[0]

    raw = _decode_signal(data)
    n = len(raw)
    fields["n_points"] = n

    # signal scale: raw counts -> mAU (0.001)
    scale = 0.001
    # time axis: infer interval from header if possible, else default
    # ChemStation stores sampling interval (min) as float at 0x00f8? try several
    interval = None
    for off in (0x00f8, 0x00fc, 0x0100, 0x0104, 0x0108, 0x010c):
        try:
            v = struct.unpack_from("<f", data, off)[0]
        except Exception:
            continue
        if 0.0001 < v < 1.0:
            interval = v
            break
    if interval is None:
        # fallback: assume run spans ~8.1 min over n points
        interval = 8.1 / max(n - 1, 1)
    fields["interval_min"] = interval

    rows = []
    for i, r in enumerate(raw):
        rows.append([i * interval, r * scale])

    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x400, "header"], [0x400, len(data), "delta-coded signal"]],
    }
