import struct

def read(data: bytes) -> dict:
    sig = data[0:4]
    version = struct.unpack_from("<f", data, 4)[0]
    nch = struct.unpack_from("<h", data, 0x78)[0]
    interval_us = struct.unpack_from("<f", data, 0x7a)[0]
    adc_range = struct.unpack_from("<f", data, 0x82)[0]
    total = struct.unpack_from("<i", data, 0x0a)[0]
    nepi = struct.unpack_from("<i", data, 0x10)[0]
    data_ptr = struct.unpack_from("<i", data, 0x28)[0] * 512
    # scale: pA per count
    scale = adc_range / 10240.0
    per_ch = total // nch
    per_sweep = per_ch // nepi
    dt = interval_us * nch * 1e-6  # seconds per sample per channel
    rate_hz = 1.0 / dt
    rows = []
    for s in range(nepi):
        for i in range(per_sweep):
            gi = s * per_sweep + i
            off = data_ptr + gi * nch * 2
            vals = struct.unpack_from("<%dh" % nch, data, off)
            t = i * dt
            rows.append([s + 1, t] + [v * scale for v in vals])
    cols = ["sweep", "time_s"] + ["ch%d_pA" % c for c in range(nch)]
    return {
        "fields": {
            "signature": sig.decode("ascii", "replace"),
            "version": version,
            "n_channels": nch,
            "sample_rate_hz": rate_hz,
            "sweeps": nepi,
            "adc_range": adc_range,
            "scale_pA_per_count": scale,
        },
        "tables": {"signal": {"columns": cols, "rows": rows}},
        "spans": [[0, data_ptr, "header"], [data_ptr, len(data), "samples"]],
    }
