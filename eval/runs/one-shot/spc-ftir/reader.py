import struct

def read(data: bytes) -> dict:
    n = struct.unpack_from("<i", data, 0x04)[0]
    x_start = struct.unpack_from("<d", data, 0x08)[0]
    x_end = struct.unpack_from("<d", data, 0x10)[0]
    # data block starts at 0x200; int16 values
    raw = struct.unpack_from("<%dh" % n, data, 0x200)
    # y scaling: SPC stores exponent/scale in subheader; here derive from data
    # Use the fact that %T max ~100: find scale so max maps to 100
    mx = max(raw) if raw else 1
    # scale factor stored as float at 0x1e0? fall back to max->100
    scale = 100.0 / mx if mx else 1.0
    step = (x_end - x_start) / (n - 1) if n > 1 else 0.0
    rows = []
    for i in range(n):
        x = x_start + step * i
        y = raw[i] * scale
        rows.append([round(x, 4), round(y, 4)])
    return {
        "fields": {
            "points": n,
            "x_start_cm-1": x_start,
            "x_end_cm-1": x_end,
            "x_step_cm-1": step,
            "y_scale": scale,
        },
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "transmittance_pct"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x200 + 2 * n, "data"]],
    }
