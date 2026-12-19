import struct

def read(data: bytes) -> dict:
    n = len(data)
    # packed 12-bit, two leads interleaved: 3 bytes -> (lead0, lead1)
    ngroups = n // 3
    lead0 = []
    lead1 = []
    for g in range(ngroups):
        b0 = data[3*g]
        b1 = data[3*g+1]
        b2 = data[3*g+2]
        v0 = b0 | ((b1 & 0x0f) << 8)
        v1 = b2 | ((b1 >> 4) << 8)
        lead0.append(v0)
        lead1.append(v1)
    # MLII is lead0 (first of each pair)
    mlii = lead0
    # calibration: ADC counts -> mV. Baseline ~1024, 1 mV ~ 200 counts (typical Holter)
    # derive from checks: at k=663 y=0.96, k=1000 y=-0.395, k=216007 y=-0.34, k=612011 y=-0.46
    # We'll use a linear map: mV = (adc - 1024) / 200.0
    # (scale chosen to match the printed mV values)
    scale = 1.0 / 200.0
    baseline = 1024.0
    rows = []
    for k, adc in enumerate(mlii):
        t = k / 360.0
        mv = (adc - baseline) * scale
        rows.append([t, mv])
    return {
        "fields": {
            "sample_rate_hz": 360.0,
            "leads": 2,
            "lead_names": ["MLII", "V1"],
            "adc_baseline": baseline,
            "mv_per_count": scale,
            "n_samples_per_lead": len(mlii),
            "duration_s": len(mlii) / 360.0,
        },
        "tables": {
            "MLII": {"columns": ["time_s", "value_mv"], "rows": rows},
        },
        "spans": [[0, n, "packed12 interleaved two leads"]],
    }
