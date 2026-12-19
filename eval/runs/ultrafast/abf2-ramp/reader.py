import struct

def read(data: bytes) -> dict:
    def i(o): return struct.unpack_from("<i", data, o)[0]
    def f(o): return struct.unpack_from("<f", data, o)[0]
    fields = {}
    fields["file_version"] = "%d.%d.%d.%d" % struct.unpack_from("<4B", data, 4)
    fields["num_samples"] = i(0x6a)
    try:
        s = data[0x142c:0x14b0].split(b"\x00")
        fields["creator"] = s[0].decode("latin1")
        fields["protocol"] = s[1].decode("latin1")
    except Exception:
        pass
    rate = float(i(0x25e))
    fields["sample_rate_hz"] = rate
    # ABF2: fSignalGain / fSignalOffset in the protocol section
    gain = f(0x2c)
    offset = f(0x30)
    fields["signal_gain"] = gain
    fields["signal_offset"] = offset
    dptr = 0x7500
    n = (len(data) - dptr) // 2
    rows = []
    for k in range(n):
        v = struct.unpack_from("<h", data, dptr + 2 * k)[0]
        rows.append([k / rate, v * gain + offset])
    return {"fields": fields,
            "tables": {"signal": {"columns": ["time_s", "value"], "rows": rows}},
            "spans": [[0, 0x200, "header"], [dptr, dptr + 2 * n, "samples"]]}
