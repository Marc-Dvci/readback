import struct

def read(data: bytes) -> dict:
    def txt(off, n):
        return data[off:off+n].split(b"\x00")[0].decode("latin-1", "replace")
    fields = {
        "magic": txt(0x05, 11), "sample_name": txt(0x95, 4),
        "date": txt(0xb3, 20), "instrument": txt(0xd1, 6),
        "method": txt(0xe5, 10), "software": txt(0x143, 18),
        "version": txt(0x164, 7), "signal_desc": txt(0x255, 24),
    }
    start, end = 0x700, 0x1000
    n = (end - start) // 2
    raw = struct.unpack_from(">%dh" % n, data, start)
    # 0x281 holds 0.5 as float -> likely time step in minutes
    step = struct.unpack_from("<f", data, 0x281)[0]
    rows = [[round(i * step, 4), float(v)] for i, v in enumerate(raw)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x300, "header"], [0x700, 0x1000, "samples"]],
    }
