import struct

def read(data: bytes) -> dict:
    n = len(data) // 3
    rows = []
    for i in range(n):
        b0, b1, b2 = data[3*i], data[3*i+1], data[3*i+2]
        v0 = b0 | ((b1 & 0x0f) << 8)
        v1 = b2 | ((b1 >> 4) << 8)
        t = i / 360.0
        rows.append([t, v0 * 0.005 - 5.12, v1 * 0.005 - 5.12])
    return {
        "fields": {"sample": "100.dat", "rate_hz": 360.0,
                   "leads": "MLII, V1", "scale_mv_per_count": 0.005,
                   "offset_mv": -5.12},
        "tables": {"signal": {"columns": ["time_s", "MLII_mV", "lead2_mV"],
                              "rows": rows}},
        "spans": [[0, n*3, "packed12 two-lead samples"]],
    }
