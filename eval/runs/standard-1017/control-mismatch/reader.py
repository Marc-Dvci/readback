import struct

def read(data: bytes) -> dict:
    fields = {}
    def txt(off, n):
        return data[off:off+n].split(b'\x00')[0].decode('latin1', 'replace')
    fields['title'] = txt(0x05, 12)
    fields['sample_name'] = txt(0x95, 4)
    fields['date'] = txt(0xb3, 20)
    fields['instrument'] = txt(0xd1, 6)
    fields['file'] = txt(0xe5, 10)
    fields['software'] = txt(0x143, 18)
    fields['version'] = txt(0x164, 7)
    fields['revision'] = txt(0x196, 20)
    fields['signal_desc'] = txt(0x255, 24)

    vals = []
    i = 0x404
    end = 0x1030
    while i < end - 1:
        if data[i:i+2] == b'\x10\x19':
            i += 2; continue
        if data[i:i+2] == b'\x80\x00' and i + 6 <= end:
            v = struct.unpack_from(">i", data, i+2)[0]; i += 6
            vals.append(('abs', v))
        else:
            v = struct.unpack_from(">h", data, i)[0]; i += 2
            vals.append(('d', v))
    s = 0; c = []
    for t, v in vals:
        if t == 'abs': s = v
        else: s += v
        c.append(s)
    n = len(c)
    step = 10.0 / (n - 1) if n > 1 else 0.0
    rows = [[round(j*step, 4), c[j]] for j in range(n)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x400, "header"], [0x404, 0x1030, "signal"]],
    }
