import struct

def read(data: bytes) -> dict:
    n = len(data)
    ngroups = n // 3
    # packed12: two 12-bit values per 3 bytes (low byte, shared nibbles, low byte)
    vals = []
    for i in range(ngroups):
        b0 = data[3*i]; b1 = data[3*i+1]; b2 = data[3*i+2]
        vals.append(b0 | ((b1 & 0x0f) << 8))
        vals.append(b2 | ((b1 & 0xf0) << 4))
    rate = 360.0
    base = 1024
    scale = 0.005  # mV per count
    rows = []
    nsamp = len(vals) // 2
    for s in range(nsamp):
        t = s / rate
        mlII = (vals[2*s] - base) * scale
        lead2 = (vals[2*s+1] - base) * scale
        rows.append([round(t, 6), round(mlII, 4), round(lead2, 4)])
    return {
        "fields": {"sample_rate_hz": rate, "n_leads": 2,
                   "baseline_counts": base, "scale_mv_per_count": scale,
                   "n_samples_per_lead": nsamp},
        "tables": {"signal": {"columns": ["time_s", "MLII_mV", "lead2_mV"],
                              "rows": rows}},
        "spans": [[0, n, "packed12 samples, 2 leads interleaved"]],
    }
