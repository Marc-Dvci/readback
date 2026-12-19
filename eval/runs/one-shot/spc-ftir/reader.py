import struct

def read(data: bytes) -> dict:
    n = struct.unpack_from("<i", data, 4)[0]
    ffirst = struct.unpack_from("<d", data, 8)[0]
    flast = struct.unpack_from("<d", data, 16)[0]
    fexp = data[3]
    # data block starts at 0x200; SPC 16-bit Y values, 4-byte stride (2-byte Y + 2-byte pad)
    # try 2-byte little-endian at 0x202 every 4 bytes as suggested by smoothness
    scale = 2.0 ** fexp
    rows = []
    step = (flast - ffirst) / (n - 1) if n > 1 else 0.0
    for i in range(n):
        off = 0x202 + i * 4
        if off + 2 > len(data):
            break
        y = struct.unpack_from("<h", data, off)[0]
        x = ffirst + i * step
        rows.append([x, y * scale])
    # log block: find text after data
    log_start = 0x1e1e
    log = data[log_start:].split(b"\x00")[0].decode("latin-1", "replace")
    fields = {
        "npts": n,
        "first_x": ffirst,
        "last_x": flast,
        "fexp": fexp,
        "log": log,
    }
    return {
        "fields": fields,
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "transmittance"], "rows": rows}},
        "spans": [[0, 512, "header"], [512, 0x1e1e, "data"], [0x1e1e, len(data), "log"]],
    }
