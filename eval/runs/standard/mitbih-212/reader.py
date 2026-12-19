import struct

def read(data: bytes) -> dict:
    n = len(data) // 3 * 2
    vals = []
    for i in range(0, len(data) - 2, 3):
        b0, b1, b2 = data[i], data[i+1], data[i+2]
        vals.append(((b1 & 0x0f) << 8) | b0)
        vals.append(((b1 & 0xf0) << 4) | b2)
    lead0 = vals[0::2]
    lead1 = vals[1::2]
    fs = 360.0
    a, b = 0.005, -5.12
    rows = []
    for k in range(len(lead0)):
        rows.append([k / fs, lead0[k] * a + b, lead1[k] * a + b])
    return {
        "fields": {"sample_rate_hz": fs, "scale_mv": a, "offset_mv": b,
                   "leads": "MLII,MLII2", "n_samples": len(lead0)},
        "tables": {"signal": {"columns": ["time_s", "mlii_mv", "lead2_mv"], "rows": rows}},
        "spans": [[0, len(data), "packed12 interleaved 2-lead samples"]],
    }
