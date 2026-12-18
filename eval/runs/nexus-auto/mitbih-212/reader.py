def read(data: bytes) -> dict:
    n = len(data)//3
    rows0, rows1 = [], []
    for i in range(n):
        o = 3*i
        nib = data[o+1]
        v0 = data[o] | ((nib >> 4) << 8)
        v1 = data[o+2] | ((nib & 0xF) << 8)
        t = i/360.0
        rows0.append((t, (v0-1024)/200.0))
        rows1.append((t, (v1-1024)/200.0))
    return {
        "fields": {"rate_hz": 360.0, "leads": 2, "samples_per_lead": n,
                   "duration_s": n/360.0, "gain_units_per_mV": 200.0, "baseline": 1024,
                   "format": "212 (byte0 lo, byte1 nibbles, byte2 lo)"},
        "tables": {
            "lead0_MLII": {"columns": ["time_s", "mV"], "rows": rows0},
            "lead1": {"columns": ["time_s", "mV"], "rows": rows1},
        },
        "spans": [[0, 3*n, "format212 samples, two interleaved leads"]],
    }
