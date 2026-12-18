import struct

def read(data: bytes) -> dict:
    n = len(data) // 3
    lead1 = []
    lead2 = []
    for i in range(n):
        b0 = data[3*i]
        b1 = data[3*i + 1]
        b2 = data[3*i + 2]
        # shared nibble byte in the middle: high nibble -> sample1, low nibble -> sample2
        s1 = b0 | ((b1 & 0xF0) << 4)
        s2 = b2 | ((b1 & 0x0F) << 8)
        if s1 >= 2048:
            s1 -= 4096
        if s2 >= 2048:
            s2 -= 4096
        lead1.append(s1)
        lead2.append(s2)

    fs = 360.0
    gain = 200.0
    baseline = 1024.0

    rows = []
    for i in range(n):
        t = i / fs
        v1 = (lead1[i] - baseline) / gain
        v2 = (lead2[i] - baseline) / gain
        rows.append([round(t, 6), round(v1, 4), round(v2, 4)])

    return {
        "fields": {
            "sample_rate_hz": fs,
            "gain_units_per_mv": gain,
            "baseline": baseline,
            "n_samples": n,
            "duration_s": n / fs,
            "leads": "MLII, V5",
        },
        "tables": {
            "ecg": {
                "columns": ["time_s", "mlii_mv", "v5_mv"],
                "rows": rows,
            }
        },
        "spans": [[0, len(data), "format212 samples (2 leads, 12-bit)"]],
    }
