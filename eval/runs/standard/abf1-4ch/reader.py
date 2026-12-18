import struct

def read(data: bytes) -> dict:
    def i(o): return struct.unpack_from("<i", data, o)[0]
    def h(o): return struct.unpack_from("<h", data, o)[0]
    def f(o): return struct.unpack_from("<f", data, o)[0]

    npts_total = i(0x0a)
    nsweep = i(0x10)
    nch = h(0x78)
    interval_us = f(0x82)
    adc_range = f(0xf4)
    resolution = i(0xfc)
    scale = adc_range / resolution
    datasec = 0x1800

    # total ADC channels from name list (10-byte entries at 0x1ba)
    n_adc = 0
    for k in range(16):
        nm = data[0x1ba + k*10: 0x1ba + k*10 + 10].strip(b"\x00 ")
        if nm:
            n_adc += 1

    rate_hz = 1e6 / interval_us / n_adc
    npts_per_chan = npts_total // nch
    npts_per_sweep = npts_per_chan // nsweep

    rows = []
    for s in range(nsweep):
        for p in range(npts_per_sweep):
            t = p / rate_hz
            base = (s * npts_per_sweep + p) * nch
            for ch in range(nch):
                raw = struct.unpack_from("<h", data, datasec + (base + ch) * 2)[0]
                rows.append([s + 1, ch, t, raw * scale])

    return {
        "fields": {"sample_rate_hz": rate_hz, "sweeps": nsweep, "channels": nch,
                   "adc_range": adc_range, "resolution": resolution, "scale": scale},
        "tables": {"signal": {"columns": ["sweep", "channel", "time_s", "value_pA"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "samples"]],
    }
