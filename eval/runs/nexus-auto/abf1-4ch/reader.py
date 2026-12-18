import struct

def read(data: bytes) -> dict:
    total  = struct.unpack_from("<I", data, 0x0a)[0]
    sweeps = struct.unpack_from("<i", data, 0x10)[0]
    nch    = struct.unpack_from("<i", data, 0x78)[0]
    adcrng = struct.unpack_from("<f", data, 0x86)[0]
    rate   = struct.unpack_from("<I", data, 0x9cc)[0] * adcrng
    scale  = adcrng / 32768.0
    dataoff = 0x1800
    nsamp  = total // (sweeps * nch)
    names = [data[0x1ba + 10*c: 0x1ba + 10*c + 10].decode("ascii", "ignore").strip() for c in range(nch)]
    rows = []
    for sw in range(sweeps):
        for i in range(nsamp):
            base = dataoff + ((sw * nsamp + i) * nch) * 2
            vals = struct.unpack_from("<" + "h" * nch, data, base)
            rows.append([sw, i / rate] + [round(v * scale, 4) for v in vals])
    return {
        "fields": {"sample_rate_hz": rate, "sweeps": sweeps, "channels": nch,
                   "samples_per_sweep": nsamp, "adc_range": adcrng,
                   "software": data[0x126:0x136].decode("ascii").strip()},
        "tables": {"signal": {"columns": ["sweep", "time_s"] + names, "rows": rows}},
        "spans": [[0, 512, "header"], [0x1800, len(data), "samples"]],
    }
