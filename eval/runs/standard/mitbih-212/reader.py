import struct

def read(data: bytes) -> dict:
    n = len(data) // 3 * 2
    vals = []
    i = 0
    while len(vals) < n:
        b0 = data[i]; b1 = data[i+1]; b2 = data[i+2]
        vals.append(b0 | ((b1 & 0x0f) << 8))
        vals.append(b2 | ((b1 & 0xf0) << 4))
        i += 3
    L0 = vals[0::2]
    L1 = vals[1::2]
    fs = 360.0
    scale = 0.005
    offset = -5.12
    rows = []
    for k in range(len(L0)):
        t = k / fs
        rows.append([round(t, 6), round((L0[k] - 1024) * scale, 4),
                     round((L1[k] - 1024) * scale, 4)])
    return {
        "fields": {"sample_rate_hz": fs, "scale_mv": scale,
                   "offset_mv": offset, "n_samples": len(L0),
                   "lead0": "MLII", "lead1": "MLI"},
        "tables": {"signal": {"columns": ["time_s", "MLII_mV", "MLI_mV"],
                              "rows": rows}},
        "spans": [[0, len(data), "packed12 interleaved 2-lead samples"]],
    }
