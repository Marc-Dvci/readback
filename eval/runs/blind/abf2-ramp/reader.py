import struct

def read(data: bytes) -> dict:
    fields = {}
    fields["signature"] = data[0:4].decode("latin1")
    rate = struct.unpack_from("<i", data, 0x216)[0]
    fields["sample_rate_hz"] = rate
    try:
        s = data[0x144b:0x144b+40].split(b"\x00")[0].decode("latin1")
        fields["protocol"] = s
    except Exception:
        pass
    fADCRange = struct.unpack_from("<f", data, 0x66a)[0]
    gain = struct.unpack_from("<f", data, 0x652)[0]
    fullscale = 1 << (struct.calcsize("<h") * 8 - 1)
    scale = fADCRange / fullscale * gain
    fields["adc_range"] = fADCRange
    fields["adc_gain"] = gain
    fields["scale"] = scale

    base = 0x1a00
    n = (len(data) - base) // 2
    rows = []
    for i in range(n):
        raw = struct.unpack_from("<h", data, base + 2*i)[0]
        rows.append([i / rate, raw * scale])
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_s", "value_mV"], "rows": rows}},
        "spans": [[0, 0x300, "header"], [0x600, 0x700, "data_header"], [base, len(data), "samples"]],
    }
