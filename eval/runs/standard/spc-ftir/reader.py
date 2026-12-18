import struct

def read(data: bytes) -> dict:
    fnpts = struct.unpack_from("<I", data, 4)[0]
    ffirst = struct.unpack_from("<d", data, 8)[0]
    flast = struct.unpack_from("<d", data, 16)[0]
    step = (flast - ffirst) / (fnpts - 1) if fnpts > 1 else 0.0
    div = struct.unpack_from("<H", data, 0x1b)[0] or 256
    rows = []
    for i in range(fnpts):
        off = 0x222 + 4 * i
        if off + 2 > len(data):
            break
        raw = struct.unpack_from("<h", data, off)[0]
        rows.append([ffirst + step * i, raw * 100.0 / (div * 100.0)])
    fields = {"npts": fnpts, "first": ffirst, "last": flast, "step": step, "divisor": div}
    for line in data[0x1de0:].decode("latin-1", "replace").split("\r\n"):
        line = line.strip()
        if "=" in line:
            k, v = line.split("=", 1)
            fields[k.strip()] = v.strip()
    return {
        "fields": fields,
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "transmittance_pct"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x222, 0x222 + 4 * fnpts, "samples"], [0x1de0, len(data), "log"]],
    }
