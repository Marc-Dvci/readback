import struct

def read(data: bytes) -> dict:
    pos = 0x400; prev = 0; vals = []
    while pos < len(data) and data[pos] == 0x10:
        cnt = data[pos+1]; pos += 2
        for _ in range(cnt):
            s = struct.unpack_from(">h", data, pos)[0]; pos += 2
            if s == -32768:
                prev = struct.unpack_from(">i", data, pos)[0]; pos += 4
            else:
                prev += s
            vals.append(prev)
    n = len(vals)
    start_ms = -struct.unpack_from(">h", data, 0x11c)[0]
    step_raw = struct.unpack_from(">h", data, 0x11e)[0]
    t0 = start_ms / 60000.0
    step = step_raw / 1800.0
    scale = 1.0 / struct.unpack_from(">h", data, 0x120)[0]
    rows = [[round(t0 + i*step, 4), round(v*scale, 4)] for i, v in enumerate(vals)]
    return {
        "fields": {"n_points": n, "scale": scale, "t_start": t0, "t_step": step},
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x400, "header"], [0x400, pos, "delta_samples"]],
    }
