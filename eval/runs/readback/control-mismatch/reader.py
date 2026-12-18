import struct

def read(data: bytes) -> dict:
    def txt(off, n):
        return data[off:off+n].split(b'\x00')[0].decode('latin-1', 'replace')
    fields = {
        "sample": txt(0x95, 16),
        "date": txt(0xb3, 24),
        "instrument": txt(0xd1, 8),
        "method": txt(0xe5, 16),
        "software": txt(0x143, 24),
        "version": txt(0x164, 8),
        "revision": txt(0x196, 24),
        "signal": txt(0x255, 32),
    }
    # scale = numerator/denominator stored in header
    num = struct.unpack_from(">H", data, 0x200)[0]
    den = struct.unpack_from(">H", data, 0x214)[0]
    scale = num / den if den else 1.0
    # time axis start/end in 1e-5 min at 0x11a
    start = struct.unpack_from(">i", data, 0x11a)[0] / 1e5
    end = struct.unpack_from(">i", data, 0x11e)[0] / 1e5
    # RLE decode of signal from 0x404 to 0x103c
    out = []
    i = 0x404
    while i < 0x103c - 1:
        w = struct.unpack_from(">H", data, i)[0]
        if w == 0x8000:
            n = struct.unpack_from(">H", data, i+2)[0]
            val = struct.unpack_from(">h", data, i+4)[0]
            out.extend([val]*n); i += 6
        else:
            out.append(struct.unpack_from(">h", data, i)[0]); i += 2
    N = len(out)
    step = (end - start) / N if N else 0
    rows = [[start + k*step, v*scale] for k, v in enumerate(out)]
    fields["start_min"] = start
    fields["end_min"] = end
    fields["scale"] = scale
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x404, "header"], [0x404, 0x103c, "signal_rle"]],
    }
