def read(data: bytes) -> dict:
    n = len(data)
    # packed12: two 12-bit values per 3 bytes, interleaved leads
    vals = []
    i = 0
    while i + 2 < n:
        v1 = data[i] | ((data[i+1] & 0x0f) << 8)
        v2 = data[i+2] | ((data[i+1] >> 4) << 8)
        vals.append(v1); vals.append(v2)
        i += 3
    def sgn(v): return v - 4096 if v >= 2048 else v
    l1 = [sgn(v) for v in vals[0::2]]
    l2 = [sgn(v) for v in vals[1::2]]
    scale = 0.005
    base = -5.12
    rows = []
    for k, v in enumerate(l1):
        rows.append([k / 360.0, round(v * scale + base, 4)])
    return {
        "fields": {"sample_rate_hz": 360.0, "leads": 2, "n_samples": len(l1),
                   "scale_mV_per_count": scale, "offset_mV": base},
        "tables": {"lead_MLII": {"columns": ["time_s", "value_mV"], "rows": rows}},
        "spans": [[0, n, "packed12 interleaved 2-lead samples"]],
    }
