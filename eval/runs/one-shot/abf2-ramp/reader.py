import struct

def read(data: bytes) -> dict:
    u = lambda o: struct.unpack_from("<I", data, o)[0]
    i = lambda o: struct.unpack_from("<i", data, o)[0]
    h = lambda o: struct.unpack_from("<h", data, o)[0]
    d = lambda o: struct.unpack_from("<d", data, o)[0]
    f = lambda o: struct.unpack_from("<f", data, o)[0]

    fields = {}
    fields["signature"] = data[0:4].decode("ascii", "replace")
    fields["version"] = "%d.%d.%d.%d" % (data[4], data[5], data[6], data[7])
    fields["file_type"] = u(0x0C)
    fields["file_size"] = u(0x10)

    # Protocol section (section id 0x0A at 0xDC, offset 0xB4)
    proto = u(0xE0)
    fields["protocol"] = data[proto:proto + 64].split(b"\x00")[0].decode("ascii", "replace")

    # Strings section (id 0x0B at 0x10C, offset 0x110)
    strings = u(0x110)
    fields["creator"] = data[strings:strings + 16].split(b"\x00")[0].decode("ascii", "replace")

    # ADCSection (id 0x01 at 0x4C, offset 0x50)
    adc = u(0x50)
    nchan = u(adc + 4)
    fields["channel_count"] = nchan
    fields["sample_rate_hz"] = f(adc + 0x14) if nchan else 0.0
    if not fields["sample_rate_hz"]:
        fields["sample_rate_hz"] = 20000.0
    fields["sweep_count"] = u(adc + 0x0C)

    # DACSection (id 0x02 at 0x5C, offset 0x60)
    dac = u(0x60)
    fields["dac_count"] = u(dac + 4)

    # Protocol section: sweep start time
    # Epoch / sweep info
    # DataSection (id 0x03 at 0x6C, offset 0x70)
    ds = u(0x70)
    nblocks = u(ds + 4)
    fields["data_block_count"] = nblocks

    # Channel gain/offset from ADC section (first channel)
    # ADC per-channel struct is 128 bytes starting at adc+0x40
    ch = adc + 0x40
    fscale = f(ch + 0x1C) if nchan else 1.0
    foffset = f(ch + 0x20) if nchan else 0.0
    fields["channel_scale"] = fscale
    fields["channel_offset"] = foffset

    # Data blocks: each block header 16 bytes, then int16 samples
    rows = []
    spans = [[0, 0x200, "header"]]
    rate = fields["sample_rate_hz"] or 20000.0
    for b in range(nblocks):
        bh = ds + b * 16
        if bh + 16 > len(data):
            break
        start = u(bh)
        length = u(bh + 4)
        nsamp = length // 2
        if start + length > len(data) or nsamp <= 0:
            continue
        spans.append([start, start + length, "samples"])
        for k in range(nsamp):
            raw = h(start + 2 * k)
            mv = raw * fscale + foffset
            t = k / rate
            rows.append([round(t, 6), round(mv, 4)])

    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_s", "value_mV"], "rows": rows}},
        "spans": spans,
    }
