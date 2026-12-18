import struct

def read(data: bytes) -> dict:
    def u16(off):
        out = []
        i = off
        while i+1 < len(data):
            c = struct.unpack_from("<H", data, i)[0]
            if c == 0: break
            out.append(chr(c)); i += 2
        return "".join(out)
    method = u16(0xa0f)
    instr = u16(0xc12)
    step = struct.unpack_from("<f", data, 0x148)[0]
    n = (len(data) - 0x1800) // 8
    rows = []
    for i in range(n):
        off = 0x1804 + i * 8
        if off + 4 > len(data): break
        sig = struct.unpack_from("<f", data, off)[0]
        rows.append([round(i * step, 6), sig])
    return {
        "fields": {"method": method, "instrument": instr, "step": step},
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "signal"]],
    }
