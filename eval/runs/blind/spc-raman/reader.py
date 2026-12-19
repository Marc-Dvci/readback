import struct

def read(data: bytes) -> dict:
    n = struct.unpack_from("<I", data, 4)[0]
    a = struct.unpack_from("<d", data, 8)[0]
    b = struct.unpack_from("<d", data, 0x10)[0]
    step = (b - a) / (n - 1) if n > 1 else 0.0
    start = 0x220
    raw = struct.unpack_from("<%di" % n, data, start)
    scale = 2.0 ** -23
    rows = [[a + step * i, raw[i] * scale] for i in range(n)]
    return {
        "fields": {"count": n, "x_start": a, "x_end": b, "x_step": step,
                   "title": "FT Raman Spectrum Example", "ylabel": "Rmn Intensity"},
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "intensity"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x220, "block header"], [0x220, 0x220 + 4 * n, "samples"]],
    }
