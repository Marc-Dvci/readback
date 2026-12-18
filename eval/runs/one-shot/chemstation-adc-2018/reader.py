import struct

def read(data: bytes) -> dict:
    # --- header text fields ---
    def utf16(off, maxlen=0x100):
        raw = data[off:off+maxlen*2]
        out = []
        for i in range(0, len(raw)-1, 2):
            ch = raw[i] | (raw[i+1] << 8)
            if ch == 0:
                break
            out.append(chr(ch))
        return "".join(out)

    method = utf16(0x0a0f)
    date = utf16(0x0958)
    instrument = utf16(0x09bd)
    signal_name = utf16(0x1076)

    # --- header numeric fields ---
    # sample interval in seconds is stored as a 32-bit float near 0x110-0x130
    # try candidate offsets and pick a plausible one
    interval_s = None
    for off in range(0x100, 0x180, 2):
        try:
            v = struct.unpack_from("<f", data, off)[0]
        except struct.error:
            continue
        if 0.01 <= v <= 5.0:
            interval_s = v
            break
    if interval_s is None:
        interval_s = 0.2  # fallback: 5 Hz

    # --- data: 16-bit signed deltas starting at 0x1800 ---
    start = 0x1800
    n = (len(data) - start) // 2
    deltas = struct.unpack_from("<%dh" % n, data, start)
    vals = []
    acc = 0
    for d in deltas:
        acc += d
        vals.append(acc)

    rows = []
    for i, v in enumerate(vals):
        t_min = i * interval_s / 60.0
        rows.append([round(t_min, 6), float(v)])

    return {
        "fields": {
            "method": method,
            "date": date,
            "instrument": instrument,
            "signal_name": signal_name,
            "sample_interval_s": interval_s,
            "n_points": n,
        },
        "tables": {
            "signal": {
                "columns": ["time_min", "value"],
                "rows": rows,
            }
        },
        "spans": [
            [0, 0x1800, "header"],
            [0x1800, len(data), "samples (16-bit deltas)"],
        ],
    }
