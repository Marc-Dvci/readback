import struct

def read(data: bytes) -> dict:
    fields = {}
    ver = struct.unpack_from("<i", data, 4)[0]
    fields["version"] = f"{ver & 0xff}.{(ver>>8)&0xff}.{(ver>>16)&0xff}.{(ver>>24)&0xff}"
    episodes = struct.unpack_from("<I", data, 0x0c)[0]
    fields["episodes"] = episodes
    secs = {}
    for i in range(18):
        blk, size, num = struct.unpack_from("<IIq", data, 0x4c + i*16)
        secs[i] = (blk, size, num)
    pblk = secs[0][0]*512
    seqint = struct.unpack_from("<f", data, pblk+0x02)[0]
    samples_per = struct.unpack_from("<i", data, pblk+0x16)[0]
    rate = 1e6/seqint if seqint else 0.0
    fields["sample_rate_hz"] = rate
    fields["samples_per_episode"] = samples_per
    ablk = secs[1][0]*512
    adcres = struct.unpack_from("<i", data, ablk+0x0)[0]
    adcrange = struct.unpack_from("<f", data, ablk+0x8)[0]
    fields["adc_range"] = adcrange
    fields["adc_resolution"] = adcres
    fields["signal_gain"] = struct.unpack_from("<f", data, ablk+0x30)[0]
    fields["instrument_scale"] = struct.unpack_from("<f", data, ablk+0x28)[0]
    fullscale = struct.unpack_from("<f", data, 0x914)[0]
    fields["full_scale"] = fullscale
    sblk, ssize, snum = secs[9]
    sstart = sblk*512
    sdata = data[sstart+44:sstart+ssize]
    strings = [s.decode("latin-1") for s in sdata.split(b"\x00") if s]
    if len(strings) >= 2:
        name = strings[1].rsplit("\\", 1)[-1]
        if name.endswith(".pro"):
            name = name[:-4]
        fields["protocol"] = name
    dblk = dnum = None
    for i in range(18):
        b, sz, n = secs[i]
        if n > 1000 and sz == 2:
            dblk, dnum = b, n
            break
    dstart = dblk*512
    scale = fullscale/float(adcres)*1000.0
    rows = []
    for ep in range(episodes):
        base = dstart + ep*samples_per*2
        for i in range(samples_per):
            raw = struct.unpack_from("<h", data, base+i*2)[0]
            t = i/rate if rate else 0.0
            rows.append([ep+1, round(t,6), round(raw*scale,4)])
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["sweep","time_s","value_mV"], "rows": rows}},
        "spans": [[0,512,"header"],[sstart, sstart+ssize, "strings"],
                  [dstart, dstart+dnum*2, "samples"]],
    }
