import struct

def read(data: bytes) -> dict:
    f = {}
    f["file_version"] = round(struct.unpack_from("<f", data, 4)[0], 4)
    f["operation_mode"] = struct.unpack_from("<h", data, 8)[0]
    f["num_sweeps"] = struct.unpack_from("<i", data, 0x10)[0]
    f["num_channels"] = struct.unpack_from("<h", data, 0x78)[0]
    interval_us = struct.unpack_from("<f", data, 0x7a)[0]
    f["sample_interval_us"] = interval_us
    nch = f["num_channels"]
    f["sample_rate_hz"] = round(1e6 / interval_us / nch, 4) if interval_us else 0.0
    f["adc_range"] = 10.0
    f["adc_resolution"] = 32768

    nsweeps = f["num_sweeps"]
    dptr = 0x1800
    total_samples = (len(data) - dptr) // 2
    per_chan = total_samples // nch
    per_sweep = per_chan // nsweeps if nsweeps else per_chan

    scale = f["adc_range"] / f["adc_resolution"]
    dt = interval_us * nch / 1e6

    rows = []
    for s in range(nsweeps):
        for i in range(per_sweep):
            t = i * dt
            base = dptr + ((s * per_sweep + i) * nch) * 2
            vals = struct.unpack_from("<%dh" % nch, data, base)
            row = [round(t, 6)]
            for c in range(nch):
                row.append(round(vals[c] * scale, 6))
            rows.append(row)

    cols = ["time_s"] + ["ch%d_pA" % c for c in range(nch)]
    return {
        "fields": f,
        "tables": {"signal": {"columns": cols, "rows": rows}},
        "spans": [[0, dptr, "header"], [dptr, len(data), "samples"]],
    }
