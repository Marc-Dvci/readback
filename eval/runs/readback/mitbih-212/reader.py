import struct

def read(data: bytes) -> dict:
    n = len(data) // 3
    t, ml2, lead2 = [], [], []
    for i in range(n):
        b0, b1, b2 = data[3*i], data[3*i+1], data[3*i+2]
        v0 = b0 | ((b1 & 0x0F) << 8)
        v1 = b2 | ((b1 & 0xF0) << 4)
        t.append(i / 360.0)
        ml2.append((v0 - 1024) / 200.0)
        lead2.append((v1 - 1024) / 200.0)
    return {
        "fields": {
            "format": "MIT-BIH 212 (two 12-bit samples per 3 bytes)",
            "sample_rate_hz": 360.0,
            "gain_adu_per_mv": 200.0,
            "baseline_adu": 1024,
            "leads": "MLII, lead2",
            "n_samples_per_lead": n,
            "duration_s": n / 360.0,
        },
        "tables": {
            "MLII": {"columns": ["time_s", "value_mv"],
                     "rows": [[t[i], ml2[i]] for i in range(n)]},
            "lead2": {"columns": ["time_s", "value_mv"],
                      "rows": [[t[i], lead2[i]] for i in range(n)]},
        },
        "spans": [[0, len(data), "packed 12-bit sample pairs (MLII, lead2)"]],
    }
