import struct

def read(data: bytes) -> dict:
    ftflg = data[0]
    fversn = data[1]
    fexp = struct.unpack_from("<h", data, 2)[0]
    fnpts = struct.unpack_from("<i", data, 4)[0]
    ffirst = struct.unpack_from("<d", data, 8)[0]
    flast = struct.unpack_from("<d", data, 16)[0]
    fhdiv = struct.unpack_from("<i", data, 24)[0]
    fbase = struct.unpack_from("<d", data, 28)[0]

    # sub-header: 4-byte subflgs, 4-byte subexp, 4-byte subindx, 4-byte subtime,
    # 4-byte subnext, 4-byte subnois, 4-byte subnpts, 4-byte subscan, 4-byte subwlevel
    subflgs = data[0x100:0x104]
    subexp = struct.unpack_from("<i", data, 0x104)[0]
    subindx = struct.unpack_from("<h", data, 0x108)[0]
    subtime = struct.unpack_from("<f", data, 0x10a)[0]
    subnext = struct.unpack_from("<i", data, 0x10e)[0]
    subnois = struct.unpack_from("<f", data, 0x112)[0]
    subnpts = struct.unpack_from("<i", data, 0x116)[0]
    subscan = struct.unpack_from("<i", data, 0x11a)[0]
    subwlevel = struct.unpack_from("<f", data, 0x11e)[0]

    # Y data: new format stores 32-bit floats (or 64-bit if subflgs bit 0x80)
    y64 = bool(subflgs[0] & 0x80)
    yoff = 0x200
    if y64:
        ys = list(struct.unpack_from("<%dd" % fnpts, data, yoff))
    else:
        ys = list(struct.unpack_from("<%df" % fnpts, data, yoff))

    # X axis: linear from ffirst to flast
    if fnpts > 1:
        step = (flast - ffirst) / (fnpts - 1)
    else:
        step = 0.0
    rows = []
    for i, y in enumerate(ys):
        rows.append([ffirst + step * i, y])

    fields = {
        "ftflg": ftflg,
        "fversn": fversn,
        "fexp": fexp,
        "fnpts": fnpts,
        "ffirst": ffirst,
        "flast": flast,
        "fhdiv": fhdiv,
        "fbase": fbase,
        "subexp": subexp,
        "subindx": subindx,
        "subtime": subtime,
        "subnext": subnext,
        "subnois": subnois,
        "subnpts": subnpts,
        "subscan": subscan,
        "subwlevel": subwlevel,
    }
    return {
        "fields": fields,
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "intensity"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x200 + fnpts * (8 if y64 else 4), "y_data"]],
    }
