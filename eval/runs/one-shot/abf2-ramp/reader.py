import struct

def read(data: bytes) -> dict:
    u32 = lambda o: struct.unpack_from("<I", data, o)[0]
    i32 = lambda o: struct.unpack_from("<i", data, o)[0]
    f32 = lambda o: struct.unpack_from("<f", data, o)[0]
    f64 = lambda o: struct.unpack_from("<d", data, o)[0]
    i16 = lambda o: struct.unpack_from("<h", data, o)[0]

    fields = {}
    fields["signature"] = data[0:4].decode("ascii", "replace")
    fields["version"] = "%d.%d.%d.%d" % (data[7], data[6], data[5], data[4])
    fields["file_info_size"] = u32(0x08)
    fields["episodes"] = u32(0x0C)
    fields["start_date"] = u32(0x10)
    fields["start_time_ms"] = u32(0x14)
    fields["stopwatch_time"] = u32(0x18)
    fields["file_type"] = struct.unpack_from("<h", data, 0x1C)[0]
    fields["data_format"] = struct.unpack_from("<h", data, 0x1E)[0]
    fields["creator_version"] = "%d.%d.%d.%d" % (data[0x3B], data[0x3A], data[0x39], data[0x38])

    # Section map: 15 entries of 16 bytes starting at 0x4C
    secs = {}
    for i in range(15):
        o = 0x4C + i * 16
        blk, nbytes, nent, esize = struct.unpack_from("<IIII", data, o)
        secs[i] = (blk, nbytes, nent, esize)
    # Strings section is index 9 (block 0xAA per dump); locate by block
    str_blk = None
    for i, (blk, nbytes, nent, esize) in secs.items():
        if blk == 0xAA:
            str_blk = blk
    # Protocol section: block 1
    proto_off = secs[0][0] * 512
    fields["protocol_path"] = data[proto_off + 0x2C:proto_off + 0x2C + 256].split(b"\0")[0].decode("ascii", "replace")

    # Strings section: list of null-terminated strings
    strings = []
    if str_blk is not None:
        so = str_blk * 512
        raw = data[so:so + 4096]
        for s in raw.split(b"\0"):
            if s:
                strings.append(s.decode("ascii", "replace"))
    fields["strings"] = strings

    # ADC section: block 2, 128 bytes, 1 entry
    adc_off = secs[1][0] * 512
    n_adc = secs[1][2]
    adc = []
    for i in range(n_adc):
        o = adc_off + i * secs[1][3]
        adc.append({
            "sampling_rate": f32(o + 0x28),
            "scale": f32(o + 0x2C),
            "offset": f32(o + 0x30),
            "units": strings[u32(o + 0x34)] if u32(o + 0x34) < len(strings) else "",
        })
    fields["adc"] = adc

    # Data section: block 0x9C40? find section with largest bytes
    data_sec = max(secs.values(), key=lambda s: s[1])
    data_off = data_sec[0] * 512
    n_samples = data_sec[1] // 2
    n_ch = max(1, len(adc))
    n_per = n_samples // n_ch

    rate = adc[0]["sampling_rate"] if adc else 20000.0
    scale = adc[0]["scale"] if adc else 1.0
    offset = adc[0]["offset"] if adc else 0.0
    units = adc[0]["units"] if adc else "mV"

    rows = []
    for i in range(n_per):
        v = i16(data_off + i * 2 * n_ch) * scale + offset
        rows.append([i / rate, v])

    fields["sample_rate_hz"] = rate
    fields["units"] = units
    fields["n_samples"] = n_per

    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_s", "value_mV"], "rows": rows}},
        "spans": [[0, 512, "header"], [0x4C, 0x13C, "section_map"],
                  [str_blk * 512 if str_blk else 0, (str_blk * 512 + 4096) if str_blk else 0, "strings"],
                  [adc_off, adc_off + 128, "adc"],
                  [data_off, data_off + data_sec[1], "samples"]],
    }
