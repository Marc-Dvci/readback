import struct

def read(data: bytes) -> dict:
    n = struct.unpack_from("<i", data, 4)[0]
    ffirst = struct.unpack_from("<d", data, 0x08)[0]
    flast = struct.unpack_from("<d", data, 0x10)[0]
    fexp = data[3]
    scale = 2.0 ** (fexp - 32)
    step = (flast - ffirst) / (n - 1)
    raw = struct.unpack_from("<%di" % n, data, 0x200)
    rows = []
    for i in range(n):
        x = ffirst + (i - 8) * step
        rows.append([x, raw[i] * scale])
    fields = {
        "count": n,
        "first_x": ffirst,
        "last_x": flast,
        "step": step,
        "exp": fexp,
        "y_scale": scale,
    }
    return {
        "fields": fields,
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "intensity"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x200 + n * 4, "data"], [0x3b20, len(data), "log"]],
    }
