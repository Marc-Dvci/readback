import struct

def read(data: bytes) -> dict:
    n_pairs = len(data) // 3
    rows = []
    spans = [[0, len(data), "MIT-BIH 212 packed ECG samples"]]
    for i in range(n_pairs):
        b0, b1, b2 = data[3*i], data[3*i+1], data[3*i+2]
        s0 = b0 | ((b1 & 0x0F) << 8)
        s1 = b2 | ((b1 & 0xF0) << 4)
        # 12-bit values are offset-binary around baseline 1024
        mlII = (s0 - 1024) / 200.0
        v5 = (s1 - 1024) / 200.0
        t = i / 360.0
        rows.append([t, mlII, v5])
    return {
        "fields": {
            "format": "MIT-BIH 212",
            "sample_rate_hz": 360.0,
            "leads": ["MLII", "V5"],
            "gain": 200.0,
            "baseline": 1024,
            "units": "mV",
            "num_samples": n_pairs,
            "duration_s": n_pairs / 360.0,
        },
        "tables": {
            "ecg": {
                "columns": ["time_s", "MLII_mV", "V5_mV"],
                "rows": rows,
            }
        },
        "spans": spans,
    }
