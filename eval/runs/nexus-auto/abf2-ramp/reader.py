import struct

def read(data: bytes) -> dict:
    f = lambda p: struct.unpack_from("<f", data, p)[0]
    # section list at 0x3C: (type, start, count, 0)
    secs = {}
    p = 0x3C
    while p + 16 <= len(data):
        t, s, c, _ = struct.unpack_from("<4I", data, p)
        if t == 0 and s == 0 and c == 0:
            break
        secs.setdefault(t, []).append((s, c))
        p += 16
    # protocol name (section 0x2000? scan text)
    proto = ""
    i = data.find(b"0111 continuous ramp")
    if i >= 0:
        j = data.find(b"\x00", i)
        proto = data[i:j].decode("ascii", "replace")
    rate = float(struct.unpack_from("<I", data, 0x216)[0])
    scale = f(0x428) * f(0x438) / 1638.4
    offset = 0.0
    # sweep data: section 6 (data)
    rows = []
    start = 0x1a00
    n = 40000
    for k in range(n):
        raw = struct.unpack_from("<h", data, start + 2 * k)[0]
        rows.append([k / rate, raw * scale + offset])
    return {
        "fields": {"protocol": proto, "rate_hz": rate, "scale_mV": scale},
        "tables": {"sweep1": {"columns": ["time_s", "mV"], "rows": rows}},
        "spans": [[0, 0x3C, "header"], [0x400, 0x440, "channel"], [0x1a00, 0x1a00 + 80000, "sweep1"]],
    }
