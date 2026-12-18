import struct

def read(data: bytes) -> dict:
    f = {}
    f["signature"] = data[0:4].decode("latin1")
    f["file_version"] = struct.unpack_from("<f", data, 4)[0]
    f["operation_mode"] = struct.unpack_from("<H", data, 8)[0]
    f["acquisition_length"] = struct.unpack_from("<I", data, 0x0A)[0]
    f["points_ignored"] = struct.unpack_from("<H", data, 0x0E)[0]
    f["sweeps"] = struct.unpack_from("<I", data, 0x10)[0]
    f["file_start_ms"] = struct.unpack_from("<H", data, 0x14)[0]
    f["synch_array_ptr"] = struct.unpack_from("<I", data, 0x18)[0]
    f["synch_array_size"] = struct.unpack_from("<I", data, 0x1C)[0]
    f["data_format"] = struct.unpack_from("<H", data, 0x20)[0]
    f["adc_num_channels"] = struct.unpack_from("<H", data, 0x3C)[0]
    f["adc_sample_interval_us"] = struct.unpack_from("<H", data, 0x3E)[0]
    f["adc_resolution"] = struct.unpack_from("<H", data, 0x44)[0]
    f["adc_range"] = struct.unpack_from("<f", data, 0x48)[0]
    f["adc_offset"] = struct.unpack_from("<f", data, 0x4C)[0]
    f["adc_scale"] = struct.unpack_from("<f", data, 0x50)[0]
    f["adc_units"] = data[0x52:0x5A].decode("latin1").strip("\x00 ")
    f["data_section_ptr"] = struct.unpack_from("<I", data, 0x5C)[0]
    f["protocol_path"] = data[0x7C:0x100].decode("latin1").strip("\x00 ")
    f["creator"] = data[0x126:0x136].decode("latin1").strip("\x00 ")
    f["modifier"] = data[0x14C6:0x14D6].decode("latin1").strip("\x00 ")

    nch = f["adc_num_channels"] or 1
    interval_us = f["adc_sample_interval_us"] or 1
    rate = 1e6 / (interval_us * nch)
    f["sample_rate_hz"] = rate

    # channel names and gains
    names = []
    for i in range(16):
        nm = data[0x1BA + i * 10:0x1BA + i * 10 + 10].decode("latin1").strip("\x00 ")
        names.append(nm)
    f["channel_names"] = names[:nch]

    # channel gains (fInstrumentScaleFactor etc.) at 0x3AA region
    gains = []
    for i in range(nch):
        g = struct.unpack_from("<f", data, 0x3AA + i * 4)[0]
        gains.append(g)
    f["channel_gains"] = gains

    # data section
    dptr = f["data_section_ptr"] or 0x1800
    nsweeps = f["sweeps"] or 1
    total_samples = (len(data) - dptr) // 2
    per_sweep = total_samples // nsweeps
    per_ch_sweep = per_sweep // nch

    rows = []
    for s in range(nsweeps):
        base = dptr + s * per_sweep * 2
        for j in range(per_ch_sweep):
            t = j / rate
            row = [s + 1, t]
            for c in range(nch):
                raw = struct.unpack_from("<h", data, base + (j * nch + c) * 2)[0]
                val = raw * f["adc_scale"] * gains[c] if gains[c] else raw * f["adc_scale"]
                row.append(val)
            rows.append(row)

    cols = ["sweep", "time_s"] + [f"ch{c}_{names[c]}" for c in range(nch)]
    return {
        "fields": f,
        "tables": {"signal": {"columns": cols, "rows": rows}},
        "spans": [[0, 0x200, "header"], [dptr, len(data), "samples"]],
    }
