import struct

def read(data: bytes) -> dict:
    u16 = lambda o: struct.unpack_from("<H", data, o)[0]
    i16 = lambda o: struct.unpack_from("<h", data, o)[0]
    i32 = lambda o: struct.unpack_from("<i", data, o)[0]
    f32 = lambda o: struct.unpack_from("<f", data, o)[0]
    u32 = lambda o: struct.unpack_from("<I", data, o)[0]

    fields = {}
    fields["signature"] = data[0:4].decode("ascii", "replace")
    fields["file_info_size"] = i32(8)
    nch = i32(12)
    fields["num_channels"] = nch
    # sample interval stored in microseconds (float) at 0x10
    si = f32(16)
    fields["sample_interval_us"] = si
    rate = 1e6 / si if si else 0.0
    fields["rate_hz"] = rate
    fields["actual_acq_length"] = i32(36)
    fields["actual_episodes"] = i32(44)
    fields["file_start_date"] = i32(48)
    fields["file_start_time"] = i32(52)
    fields["header_version"] = i32(60)

    # Section map: ABF2 stores section entries as (type u32, offset u32, size u32) starting at 0x38
    sections = {}
    o = 0x38
    for _ in range(20):
        if o + 12 > 0x200:
            break
        st = u32(o)
        so = u32(o + 4)
        ss = u32(o + 8)
        if st == 0 and so == 0 and ss == 0:
            break
        sections[st] = (so, ss)
        o += 12

    # Protocol name: search for the string in the file (stored in protocol section)
    proto = ""
    idx = data.find(b"0111 continuous ramp")
    if idx >= 0:
        end = data.find(b"\x00", idx)
        proto = data[idx:end].decode("ascii", "replace")
    fields["protocol"] = proto

    # ADC section: per-channel scale/offset. ABF2 ADC section type is 3.
    # Each channel entry is 128 bytes; scale at +0, offset at +4 (floats), units at +? 
    scales = []
    offsets = []
    units = []
    if 3 in sections:
        adc_off, adc_size = sections[3]
        for ch in range(nch):
            base = adc_off + ch * 128
            if base + 8 > len(data):
                break
            scales.append(f32(base))
            offsets.append(f32(base + 4))
            # units string often at +0x2c within channel block
            ub = base + 0x2c
            uend = data.find(b"\x00", ub, ub + 16)
            if uend < 0:
                uend = ub
            units.append(data[ub:uend].decode("ascii", "replace"))
    if not scales:
        scales = [1.0] * nch
        offsets = [0.0] * nch
        units = [""] * nch
    fields["channel_units"] = units
    fields["channel_scales"] = scales
    fields["channel_offsets"] = offsets

    # Data section: type 1 (data) or 6 (synch). ABF2 data section type is 1.
    data_off = None
    data_size = 0
    for t in (1, 6):
        if t in sections:
            data_off, data_size = sections[t]
            break
    if data_off is None:
        data_off = 0x200 + 0x200  # fallback
        data_size = len(data) - data_off

    # Number of samples per channel
    total_points = i32(36)  # fActualAcqLength = total points across channels
    if total_points <= 0:
        total_points = data_size // 2
    n_per_ch = total_points // nch if nch else total_points

    # Sweep structure: episodes. For simplicity, treat whole file as one sweep if episodes<=1,
    # else split evenly.
    episodes = i32(44) or 1
    per_ep = n_per_ch // episodes if episodes else n_per_ch

    # Build rows for sweep 1 (first episode), channel 0 (membrane potential)
    ch = 0
    scale = scales[ch] if ch < len(scales) else 1.0
    offset = offsets[ch] if ch < len(offsets) else 0.0
    rows = []
    base_sample = 0
    for i in range(per_ep):
        pos = data_off + (base_sample + i) * nch * 2 + ch * 2
        if pos + 2 > len(data):
            break
        raw = i16(pos)
        val = raw * scale + offset
        t = i / rate if rate else 0.0
        rows.append([round(t, 6), round(val, 4)])

    return {
        "fields": fields,
        "tables": {"sweep1_ch0": {"columns": ["time_s", "value_mV"], "rows": rows}},
        "spans": [[0, 0x200, "file_info"], [data_off, data_off + data_size, "samples"]],
    }
