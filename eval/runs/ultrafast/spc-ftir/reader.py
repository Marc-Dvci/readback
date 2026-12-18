import struct

def read(data: bytes) -> dict:
    n = struct.unpack_from("<I", data, 4)[0]
    ffirst = struct.unpack_from("<d", data, 8)[0]
    flast = struct.unpack_from("<d", data, 0x10)[0]
    step = (flast - ffirst) / (n - 1) if n > 1 else 0.0
    # data starts at 0x220, 4-byte little-endian ints, scale 2^24
    scale = float(2 ** 24)
    rows = []
    for i in range(n):
        raw = struct.unpack_from("<i", data, 0x220 + 4 * i)[0]
        wn = ffirst + step * i
        rows.append([round(wn, 4), raw / scale])
    return {
        "fields": {
            "count": n,
            "first_wavenumber": ffirst,
            "last_wavenumber": flast,
            "step": step,
            "title": data[0x58:0x6e].split(b"\x00")[0].decode("latin-1"),
        },
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "transmittance_pct"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x220, "subfile_header"], [0x220, 0x220 + 4 * n, "data"]],
    }
