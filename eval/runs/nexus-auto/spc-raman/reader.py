import struct

def read(data: bytes) -> dict:
    n = struct.unpack_from("<i", data, 4)[0]
    ffirst, flast = struct.unpack_from("<dd", data, 8)
    step = (flast - ffirst) / (n - 1)
    title = data[0x58:0x108].split(b"\x00")[0].decode("ascii", "replace").strip()
    unit = data[0xdb:0x100].split(b"\x00")[0].decode("ascii", "replace").strip()
    raw = struct.unpack_from("<%di" % n, data, 0x220)
    scale = 1.0 / (1 << 23)
    rows = [[ffirst + i * step, raw[i] * scale] for i in range(n)]
    fields = {
        "points": n,
        "x_first": ffirst,
        "x_last": flast,
        "x_step": step,
        "title": title,
        "y_label": unit,
    }
    # trailing log block
    log = data[0x3b20:].decode("ascii", "replace")
    for line in log.replace("\r\n", "\n").split("\n"):
        if "=" in line:
            k, v = line.split("=", 1)
            fields[k.strip()] = v.strip()
    return {
        "fields": fields,
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "intensity"], "rows": rows}},
        "spans": [[0, 0x220, "header"], [0x220, 0x220 + 4 * n, "samples"], [0x3b20, len(data), "log"]],
    }
