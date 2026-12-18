import struct

def read(data: bytes) -> dict:
    f = {}
    f["magic"] = data[0:4].decode("ascii", "replace")
    f["version"] = struct.unpack_from("<f", data, 0x4)[0]
    f["n_sweeps"] = struct.unpack_from("<i", data, 0x10)[0]
    f["date_int"] = struct.unpack_from("<i", data, 0x14)[0]
    f["time_int"] = struct.unpack_from("<i", data, 0x18)[0]
    f["n_channels"] = struct.unpack_from("<i", data, 0x78)[0]
    f["rate_scale"] = struct.unpack_from("<f", data, 0x81)[0]
    f["scale_mV"] = struct.unpack_from("<f", data, 0x88)[0]
    f["adc_units"] = struct.unpack_from("<H", data, 0x8e)[0]
    f["title"] = data[0x1322:0x1322+40].decode("ascii", "replace").strip()
    f["app"] = data[0x14c6:0x14c6+20].decode("ascii", "replace").strip()

    names, rates = [], []
    for i in range(8):
        o = 0x1ba + i * 10
        names.append(data[o:o+10].decode("ascii", "replace").strip())
        rates.append(struct.unpack_from(">H", data, o + 1)[0])
    nch = f["n_channels"]
    rate_hz = float(rates[0])
    f["sample_rate_hz"] = rate_hz
    f["channel_names"] = names[:nch]

    footer_scale = struct.unpack_from("<f", data, 0x4fa02)[0]
    f["footer_scale_mV"] = footer_scale
    # 3276.8 LSB per pA = rate_scale / (2*adc_units * footer_scale)
    lsb_per_pA = f["rate_scale"] / (2.0 * f["adc_units"] * footer_scale)
    f["lsb_per_pA"] = lsb_per_pA

    base = 0x1800
    ns = (0x4fa00 - base) // (f["n_sweeps"] * nch * 2)
    f["samples_per_sweep"] = ns

    rows = []
    for sw in range(f["n_sweeps"]):
        for i in range(ns):
            t = i / rate_hz
            for ch in range(nch):
                off = base + ((sw * nch * ns + i * nch + ch) * 2)
                raw = struct.unpack_from("<h", data, off)[0]
                rows.append([sw + 1, ch, round(t, 6), raw / lsb_per_pA])

    return {
        "fields": f,
        "tables": {"signal": {"columns": ["sweep", "channel", "time_s", "value_pA"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, 0x4fa00, "samples"], [0x4fa00, len(data), "footer"]],
    }
