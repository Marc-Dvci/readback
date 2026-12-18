import struct

def read(data: bytes) -> dict:
    npts = struct.unpack_from("<I", data, 4)[0]
    first = struct.unpack_from("<d", data, 8)[0]
    last = struct.unpack_from("<d", data, 0x10)[0]
    scale = 1.0 / (2 ** 23)
    start = 0x220
    vals = struct.unpack_from("<%di" % npts, data, start)
    step = (last - first) / (npts - 1) if npts > 1 else 0.0
    rows = []
    for i in range(npts):
        rows.append([first + step * i, vals[i] * scale])
    return {
        "fields": {
            "npts": npts,
            "first_x": first,
            "last_x": last,
            "y_scale": scale,
        },
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "intensity"], "rows": rows}},
        "spans": [[0, 0x220, "header"], [0x220, 0x220 + npts * 4, "data"]],
    }
