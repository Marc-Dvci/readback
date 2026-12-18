import struct

def read(data: bytes) -> dict:
    ftflg = data[0]
    fversn = data[1]
    fnpts = struct.unpack_from("<i", data, 4)[0]
    ffirst, flast = struct.unpack_from("<dd", data, 8)
    fnsub = struct.unpack_from("<i", data, 0x18)[0]
    fxtype, fytype = struct.unpack_from("<hh", data, 0x1c)
    fields = {
        "ftflg": ftflg, "fversn": fversn, "fnpts": fnpts,
        "ffirst": ffirst, "flast": flast, "fnsub": fnsub,
        "fxtype": fxtype, "fytype": fytype,
    }
    # log text block
    log = data[0x1e20:0x1f98].decode("latin-1", "replace").strip("\x00")
    fields["log"] = log
    # Y data: try 16-bit signed with exponent scaling, starting at 0x200
    fexp = struct.unpack_from("<h", data, 0x02)[0]
    fields["fexp_raw"] = fexp
    y = struct.unpack_from("<%dh" % fnpts, data, 0x200)
    scale = 2.0 ** fexp if -30 < fexp < 30 else 1.0
    rows = []
    step = (flast - ffirst) / (fnpts - 1) if fnpts > 1 else 0.0
    for i in range(fnpts):
        rows.append([ffirst + step * i, y[i] * scale])
    return {
        "fields": fields,
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "value"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x200 + 2 * fnpts, "y_data"], [0x1e20, 0x1f98, "log"]],
    }
