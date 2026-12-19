import struct

def read(data: bytes) -> dict:
    def txt(off, n):
        return data[off:off+n].split(b"\x00")[0].decode("latin-1", "replace")
    fields = {
        "signature": txt(0x05, 12), "sample": txt(0x95, 8),
        "date": txt(0xb3, 20), "instrument": txt(0xd1, 8),
        "method": txt(0xe5, 12), "software": txt(0x143, 20),
        "version": txt(0x164, 10), "revision": txt(0x196, 20),
        "signal": txt(0x255, 30),
    }
    off = 0x400; prev = 0; vals = []
    while off < len(data) - 1:
        hdr = data[off]; cnt = data[off+1]
        if hdr == 0 and cnt == 0:
            break
        off += 2
        for _ in range(cnt):
            if off + 2 > len(data):
                break
            step = struct.unpack_from(">h", data, off)[0]; off += 2
            if step == -32768:
                prev = struct.unpack_from(">i", data, off)[0]; off += 4
            else:
                prev += step
            vals.append(prev)
    n = len(vals)
    step_t = 0.006568
    rows = [[i * step_t, v / 1000.0] for i, v in enumerate(vals)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x300, "header"], [0x400, off, "delta signal"]],
    }
