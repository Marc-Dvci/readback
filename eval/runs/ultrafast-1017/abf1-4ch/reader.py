import struct

def read(data: bytes) -> dict:
    d = data
    sig = d[0:4].decode('latin1')
    ver = struct.unpack_from("<f", d, 4)[0]
    opmode = struct.unpack_from("<h", d, 8)[0]
    acqlen = struct.unpack_from("<i", d, 0x0a)[0]
    episodes = struct.unpack_from("<i", d, 0x10)[0]
    dptr = struct.unpack_from("<i", d, 0x28)[0] * 512
    nch = struct.unpack_from("<h", d, 0x78)[0]
    interval = struct.unpack_from("<f", d, 0x7a)[0]  # us per sample (all channels)
    adcrange = struct.unpack_from("<f", d, 0x86)[0]
    res = 32768
    rate = 1e6 / interval / nch if interval else 0.0
    scale = adcrange / res
    # units per channel
    units = []
    for i in range(nch):
        u = d[0x25a + 8*i:0x25a + 8*i + 8].split(b'\x00')[0].decode('latin1').strip()
        units.append(u)
    total = acqlen
    per_ep = total // episodes if episodes else total
    per_ch = per_ep // nch
    rows = []
    for ep in range(episodes):
        base = dptr + ep * per_ep * 2
        for s in range(per_ch):
            t = s / rate if rate else 0.0
            row = [ep + 1, round(t, 6)]
            for ch in range(nch):
                raw = struct.unpack_from("<h", d, base + (s * nch + ch) * 2)[0]
                row.append(raw * scale)
            rows.append(row)
    cols = ["sweep", "time_s"] + ["ch%d_%s" % (i, units[i]) for i in range(nch)]
    return {
        "fields": {"signature": sig, "version": round(ver, 4), "operation_mode": opmode,
                   "episodes": episodes, "channels": nch, "sample_rate_hz": round(rate, 3),
                   "adc_range": adcrange, "units": units},
        "tables": {"signal": {"columns": cols, "rows": rows}},
        "spans": [[0, 0x1800, "header"], [dptr, len(d), "samples"]],
    }
