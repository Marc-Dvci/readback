import struct

def read(data: bytes) -> dict:
    fnpts = struct.unpack_from("<i", data, 4)[0]
    ffirst = struct.unpack_from("<d", data, 8)[0]
    flast = struct.unpack_from("<d", data, 16)[0]
    fxtype = data[28]
    fytype = data[29]
    # data starts at 0x220 (after 32-byte subheader at 0x200)
    off = 0x220
    raw = struct.unpack_from("<%di" % fnpts, data, off)
    scale = 2.0 ** 24
    rows = []
    for k in range(fnpts):
        if fnpts > 1:
            x = ffirst + (flast - ffirst) * k / (fnpts - 1)
        else:
            x = ffirst
        rows.append([x, raw[k] / scale])
    # header text
    fields = {
        "fnpts": fnpts,
        "ffirst": ffirst,
        "flast": flast,
        "fxtype": fxtype,
        "fytype": fytype,
    }
    return {
        "fields": fields,
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "transmittance_pct"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x220, "subheader"], [0x220, 0x220 + fnpts * 4, "samples"]],
    }
