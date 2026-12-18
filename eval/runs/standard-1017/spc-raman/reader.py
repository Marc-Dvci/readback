import struct

def read(data: bytes) -> dict:
    count = struct.unpack_from("<i", data, 4)[0]
    xstart = struct.unpack_from("<d", data, 8)[0]
    xend = struct.unpack_from("<d", data, 16)[0]
    xunits = struct.unpack_from("<i", data, 24)[0]
    yunits = struct.unpack_from("<i", data, 28)[0]
    step = (xend - xstart) / (count - 1) if count > 1 else 0.0
    start = 0x220
    scale = 1.0 / 8388608.0
    raw = struct.unpack_from("<%di" % count, data, start)
    rows = []
    for i in range(count):
        rows.append([xstart + i * step, raw[i] * scale])
    return {
        "fields": {
            "count": count,
            "x_start": xstart,
            "x_end": xend,
            "x_step": step,
            "x_units": xunits,
            "y_units": yunits,
        },
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "intensity"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x220, "subheader"], [0x220, start + count * 4, "data"], [0x3b20, len(data), "log"]],
    }
