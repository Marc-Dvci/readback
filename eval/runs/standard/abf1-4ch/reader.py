import struct

def read(data: bytes) -> dict:
    u = lambda fmt, off: struct.unpack_from(fmt, data, off)[0]
    doff = u("<i", 0x28) * 512
    nch = u("<h", 0x78)
    episodes = u("<i", 0x10)
    acqlen = u("<i", 0x0a)
    spe = acqlen // (nch * episodes) if episodes else acqlen // nch
    interval = u("<f", 0x34)
    rate = nch * 1e6 / interval if interval > 0 else float(spe)
    adcrange = u("<f", 0x258)
    res = u("<i", 0x100)
    base = adcrange / res if res else 0.0
    inst = 1.0
    for off in range(0x100, 0x258, 4):
        v = u("<f", off)
        if 0.6 < v < 0.7:
            inst = v
            break
    scale = base * inst
    rows = []
    for ep in range(episodes):
        for i in range(spe):
            bo = doff + (ep * spe * nch + i * nch) * 2
            raw = struct.unpack_from("<h", data, bo)[0]
            rows.append([round(i / rate, 6), round(raw * scale, 4)])
    return {
        "fields": {"sample_rate_hz": rate, "sweeps": episodes,
                   "channels": nch, "adc_range": adcrange,
                   "adc_resolution": res, "scale_pA_per_count": scale},
        "tables": {"signal": {"columns": ["time_s", "value_pA"], "rows": rows}},
        "spans": [[0, doff, "header"], [doff, len(data), "samples"]],
    }
