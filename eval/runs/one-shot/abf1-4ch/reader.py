import struct

def read(data: bytes) -> dict:
    u = lambda fmt, off: struct.unpack_from(fmt, data, off)[0]
    fields = {}
    fields["signature"] = data[0:4].decode("latin-1")
    fields["version"] = round(u("<f", 4), 4)
    fields["operation_mode"] = u("<h", 8)
    acq_len = u("<i", 0x0A)
    fields["actual_acq_length"] = acq_len
    fields["num_points_ignored"] = u("<h", 0x0E)
    fields["group_count"] = u("<i", 0x10)
    fields["file_size"] = u("<i", 0x14)
    fields["adc_sample_interval_us"] = u("<f", 0x18)
    fields["synch_time_unit"] = u("<f", 0x1C)
    fields["seconds_per_run"] = u("<f", 0x20)
    fields["num_samples_per_event"] = u("<i", 0x24)
    fields["samples_per_event"] = u("<i", 0x28)
    fields["file_start_ms"] = u("<h", 0x2C)
    fields["adc_range"] = u("<h", 0x2E)
    fields["creator"] = data[0x126:0x136].decode("latin-1").strip()

    # channel count and per-channel info
    nchan = u("<h", 0x78) if 0x78 + 2 <= len(data) else 0
    if nchan <= 0 or nchan > 16:
        nchan = 4
    fields["channel_count"] = nchan

    # ABF1: channel gain/offset arrays at 0x110 (fInstrumentScaleFactor),
    # 0x150 (fInstrumentOffset), 0x190 (fSignalGain), 0x1D0 (fSignalOffset)
    # Use the classic ABF1 layout: gains at 0x110, offsets at 0x150.
    def arr_f(off, n):
        return [u("<f", off + 4 * i) for i in range(n)]
    scale = arr_f(0x110, nchan)
    offset = arr_f(0x150, nchan)
    # ADC units per bit: 10V / 32768 with adc_range factor
    adc_range = fields["adc_range"] or 1
    adc_per_bit = 10.0 / 32768.0 / adc_range

    # sample rate per channel
    interval = fields["adc_sample_interval_us"]
    if interval and interval > 0:
        rate = 1e6 / (interval * nchan)
    else:
        rate = 20000.0
    fields["sample_rate_hz"] = round(rate, 3)

    # data block
    data_start = 0x1800
    npts = acq_len // nchan if nchan else 0
    # samples per sweep
    spe = fields["samples_per_event"] or (npts // max(fields["group_count"], 1))
    if spe <= 0:
        spe = npts // max(fields["group_count"], 1)
    nsweeps = fields["group_count"] or 1
    fields["sweeps"] = nsweeps
    fields["points_per_sweep"] = spe

    rows = []
    for sw in range(nsweeps):
        for i in range(spe):
            base = data_start + 2 * (sw * spe * nchan + i * nchan)
            if base + 2 * nchan > len(data):
                break
            t = i / rate
            row = [round(t, 6)]
            for ch in range(nchan):
                raw = struct.unpack_from("<h", data, base + 2 * ch)[0]
                val = (raw * adc_per_bit) * scale[ch] + offset[ch]
                row.append(round(val, 4))
            rows.append(row)

    cols = ["time_s"] + [f"ch{ch}_pA" for ch in range(nchan)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": cols, "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "samples"]],
    }
