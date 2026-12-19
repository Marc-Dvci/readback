import struct

def read(data: bytes) -> dict:
    n = struct.unpack_from("<I", data, 4)[0]
    xstart = struct.unpack_from("<d", data, 0x8)[0]
    xend = struct.unpack_from("<d", data, 0x10)[0]
    scale = float(2 ** 23)
    dx = (xend - xstart) / (n - 1) if n > 1 else 0.0
    vals = struct.unpack_from("<%di" % n, data, 0x220)
    rows = []
    for i in range(n):
        rows.append([xstart + i * dx, vals[i] / scale])
    fields = {
        "count": n,
        "x_start_cm-1": xstart,
        "x_end_cm-1": xend,
        "x_step_cm-1": dx,
        "y_scale": scale,
        "title": data[0x58:0x78].split(b"\x00")[0].decode("latin-1"),
        "y_label": data[0xdb:0xf0].split(b"\x00")[0].decode("latin-1"),
    }
    # trailing log text
    log = data[0x3b20:].decode("latin-1", "replace")
    fields["log"] = log
    return {
        "fields": fields,
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "intensity"], "rows": rows}},
        "spans": [[0, 0x220, "header"], [0x220, 0x220 + n * 4, "samples"], [0x3b20, len(data), "log"]],
    }
