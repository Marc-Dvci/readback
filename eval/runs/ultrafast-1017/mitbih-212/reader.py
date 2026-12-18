import struct

def read(data: bytes) -> dict:
    N = len(data) // 3
    rows = []
    for i in range(N):
        b0, b1, b2 = data[3*i], data[3*i+1], data[3*i+2]
        a = b0 | ((b1 & 0x0f) << 8)
        b = b2 | ((b1 & 0xf0) << 4)
        rows.append([i / 360.0, (a - 1024) / 200.0, (b - 1024) / 200.0])
    return {
        "fields": {"sample": "100.dat", "rate_hz": 360.0,
                   "lead1": "MLII", "lead2": "V1",
                   "lead1_scale_mv": 1/200.0, "lead1_offset": 1024},
        "tables": {"signal": {"columns": ["time_s", "mlii_mv", "lead2_mv"], "rows": rows}},
        "spans": [[0, len(data), "packed12 two-lead samples"]],
    }
