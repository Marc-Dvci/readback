import struct

def read(data: bytes) -> dict:
    n = 0x7c6 // 2
    vals = [struct.unpack_from(">h", data, i*2)[0] for i in range(n)]
    wl = struct.unpack_from(">d", data, 0x7c6)[0]
    rows = [[i, v] for i, v in enumerate(vals)]
    return {
        "fields": {"wavelength": round(wl)},
        "tables": {"signal": {"columns": ["index", "raw"], "rows": rows}},
        "spans": [[0, 0x7c6, "int16be signal"], [0x7c6, 0x7ce, "wavelength f8be"]],
    }
