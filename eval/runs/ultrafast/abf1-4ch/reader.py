import struct

def read(data: bytes) -> dict:
    nch = struct.unpack_from("<i", data, 0x78)[0]
    interval_us = struct.unpack_from("<f", data, 0x7a)[0]
    adc_range = struct.unpack_from("<f", data, 0xf4)[0]
    full = struct.unpack_from("<i", data, 0xfc)[0]
    nsweep = struct.unpack_from("<i", data, 0x60)[0]
    total = struct.unpack_from("<i", data, 0x0a)[0]
    dptr = struct.unpack_from("<i", data, 0x28)[0] * 512
    per_ep = total // nsweep
    per_ch = per_ep // nch
    rate = 1.0 / (interval_us * 1e-6 * nch)
    scale = adc_range / full
    rows = []
    for sw in range(nsweep):
        base = dptr + sw * per_ep * 2
        for i in range(per_ch):
            t = i / rate
            for ch in range(nch):
                v = struct.unpack_from("<h", data, base + (i * nch + ch) * 2)[0] * scale
                rows.append([sw + 1, ch, round(t, 6), round(v, 4)])
    return {
        "fields": {"sample_rate_hz": rate, "sweeps": nsweep, "channels": nch,
                   "adc_range": adc_range, "interval_us": interval_us},
        "tables": {"signal": {"columns": ["sweep", "channel", "time_s", "value_pA"], "rows": rows}},
        "spans": [[0, dptr, "header"], [dptr, len(data), "samples"]],
    }
