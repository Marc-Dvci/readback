import struct

def read(data: bytes) -> dict:
    def u16(off, n):
        return data[off:off+n].decode("utf-16le", "replace").rstrip("\x00")
    fields = {"method": u16(0xa0f,80), "instrument": u16(0xc12,40),
              "date": u16(0x958,40), "signal_name": u16(0x1076,40)}
    scale = struct.unpack_from(">i", data, 0x1d02)[0] / 100.0
    n = (0x6200-0x1804)//8
    start, step = 0.913, 0.091
    rows = []
    for i in range(n):
        sig = struct.unpack_from("<h", data, 0x1804+8*i)[0]/1600.0 * scale
        rows.append([start+step*i, sig])
    return {"fields": fields,
            "tables": {"signal": {"columns": ["time_min","value"], "rows": rows}},
            "spans": [[0,0x200,"header"],[0x1800,0x6200,"signal"]]}
