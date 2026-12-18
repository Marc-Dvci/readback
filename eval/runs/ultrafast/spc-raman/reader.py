import struct

def read(data: bytes) -> dict:
    n = struct.unpack_from("<I", data, 4)[0]
    firstx = struct.unpack_from("<d", data, 0x8)[0]
    lastx = struct.unpack_from("<d", data, 0x10)[0]
    scale = float(1 << 23)
    start = 0x220
    rows = []
    for i in range(n):
        x = firstx + i * (lastx - firstx) / (n - 1)
        y = struct.unpack_from("<i", data, start + 4 * i)[0] / scale
        rows.append([x, y])
    return {
        "fields": {"count": n, "first_x": firstx, "last_x": lastx},
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "intensity"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x220, "subheader"], [0x220, start + 4 * n, "samples"], [0x3b20, len(data), "log"]],
    }
