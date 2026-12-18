import struct, re

def read(data: bytes) -> dict:
    def txt(off, n):
        return data[off:off+n].split(b'\x00')[0].decode('latin-1')
    fields = {
        "method": txt(0xe5, 16),
        "date": txt(0xb3, 24),
        "instrument": txt(0xd1, 8),
        "software": txt(0x143, 20),
        "version": txt(0x164, 8),
        "signal_desc": txt(0x255, 30),
    }
    m = re.search(r'Sig=(\d+)', fields["signal_desc"])
    if m:
        fields["wavelength"] = int(m.group(1))
    cal = struct.unpack_from(">d", data, 0x124)[0]
    fields["calibration"] = round(cal, 3)

    vals = []
    i = 0x404
    while i < 0xa12 - 1:
        if data[i] == 0x80 and data[i+1] == 0 and data[i+2] == 0:
            i += 4; continue
        v = struct.unpack_from(">h", data, i)[0]
        if v == 0x1019:
            i += 2; continue
        vals.append(v); i += 2

    n = len(vals)
    scale = cal / 52428.0
    # time axis: total run time from header i2be at 0xfc (56) is not minutes;
    # derive step so the data spans the run. Use header value as total minutes.
    t_total = struct.unpack_from(">h", data, 0xfc)[0]
    step = t_total / n if n else 0.0
    rows = [[round(k*step, 4), round(v*scale, 3)] for k, v in enumerate(vals)]
    fields["n_points"] = n
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x400, "header"], [0x404, 0xa12, "signal"], [0xa12, 0xfc0, "peak_table"]],
    }
