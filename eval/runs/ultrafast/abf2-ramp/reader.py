import struct

def read(data: bytes) -> dict:
    fields = {}
    i = data.find(b"0111 continuous ramp")
    if i >= 0:
        j = i
        while j > 0 and 32 <= data[j-1] < 127: j -= 1
        k = i
        while k < len(data) and 32 <= data[k] < 127: k += 1
        fields["protocol"] = data[j:k].decode("latin1")
    rate = float(struct.unpack_from("<i", data, 0x216)[0])
    fields["sample_rate_hz"] = rate
    a = 0x400
    iscale = struct.unpack_from("<f", data, a+0x14)[0]
    ioffset = struct.unpack_from("<f", data, a+0x18)[0]
    sgain = struct.unpack_from("<f", data, a+0x1c)[0]
    soffset = struct.unpack_from("<f", data, a+0x20)[0]
    tgain = struct.unpack_from("<f", data, a+0x24)[0]
    fields["instrument_scale"] = iscale
    fields["signal_gain"] = sgain
    fields["signal_offset"] = soffset
    fields["telegraph_gain"] = tgain
    start = 0x1a00
    n = struct.unpack_from("<q", data, 0xf4)[0]
    n = min(n, (len(data)-start)//2)
    gain = iscale * sgain * tgain
    off = ioffset - soffset
    vals = struct.unpack_from("<%dh" % n, data, start)
    rows = [[i/rate, v*gain + off] for i, v in enumerate(vals)]
    return {"fields": fields,
            "tables": {"signal": {"columns": ["time_s","value_mV"], "rows": rows}},
            "spans": [[0,0x14c,"header"],[a,a+128,"adc"],[start,start+2*n,"samples"]]}
