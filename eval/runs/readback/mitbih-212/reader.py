import struct

def read(data: bytes) -> dict:
    n = len(data)
    # packed12: two 12-bit samples per 3 bytes (low byte, shared nibbles, low byte)
    vals = []
    i = 0
    while i + 2 < n:
        b0, b1, b2 = data[i], data[i+1], data[i+2]
        vals.append(b0 | ((b1 & 0x0f) << 8))
        vals.append(b2 | ((b1 & 0xf0) << 4))
        i += 3
    # two interleaved leads; even indices = lead MLII
    lead0 = vals[0::2]
    lead1 = vals[1::2]
    fs = 360.0
    baseline = 1024.0
    scale = 1.0 / 200.0
    rows = []
    for idx, raw in enumerate(lead0):
        rows.append([idx / fs, (raw - baseline) * scale])
    return {
        "fields": {"sample": "packed12 two-lead ECG", "rate_hz": fs,
                   "lead": "MLII", "baseline": baseline, "mv_per_unit": scale},
        "tables": {"signal": {"columns": ["time_s", "mv"], "rows": rows}},
        "spans": [[0, n, "packed12 two-lead samples"]],
    }
