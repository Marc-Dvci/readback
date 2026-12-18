import struct

def read(data: bytes) -> dict:
    count = struct.unpack_from("<I", data, 4)[0]
    x_start = struct.unpack_from("<d", data, 8)[0]
    x_end = struct.unpack_from("<d", data, 0x10)[0]
    step = (x_end - x_start) / (count - 1) if count > 1 else 0.0
    base = 0x220
    scale = 1.0 / (2 ** 24)
    rows = []
    for i in range(count):
        raw = struct.unpack_from("<i", data, base + i * 4)[0]
        x = x_start + i * step
        rows.append([round(x, 4), round(raw * scale, 6)])
    return {
        "fields": {
            "count": count,
            "x_start_cm-1": x_start,
            "x_end_cm-1": x_end,
            "x_step_cm-1": round(step, 6),
            "y_scale": scale,
        },
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "transmittance_pct"], "rows": rows}},
        "spans": [[0, 0x220, "header"], [0x220, 0x220 + count * 4, "spectrum"]],
    }
