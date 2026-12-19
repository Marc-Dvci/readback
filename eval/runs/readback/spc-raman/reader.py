import struct

def read(data: bytes) -> dict:
    count = struct.unpack_from("<I", data, 4)[0]
    x0 = struct.unpack_from("<d", data, 0x8)[0]
    x1 = struct.unpack_from("<d", data, 0x10)[0]
    scale = 2.0 ** -23
    vals = struct.unpack_from("<%di" % count, data, 0x220)
    rows = []
    for i in range(count):
        x = x0 + (x1 - x0) * i / (count - 1)
        rows.append([x, vals[i] * scale])
    return {
        "fields": {"count": count, "x_start": x0, "x_end": x1, "scale": scale},
        "tables": {"spectrum": {"columns": ["wavenumber", "intensity"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x220, "subfile_header"],
                  [0x220, 0x220 + 4 * count, "data"]],
    }
