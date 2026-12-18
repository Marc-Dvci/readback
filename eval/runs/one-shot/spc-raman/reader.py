import struct

def read(data: bytes) -> dict:
    flags = struct.unpack_from("<I", data, 0)[0]
    npts = struct.unpack_from("<i", data, 4)[0]
    # log-axis params (used when flag bit 0x80 set): first/last x and y
    xfirst = struct.unpack_from("<f", data, 0x10)[0]
    xlast = struct.unpack_from("<f", data, 0x14)[0]
    yfirst = struct.unpack_from("<f", data, 0x18)[0]
    ylast = struct.unpack_from("<f", data, 0x1c)[0]

    # text fields
    def txt(off, n):
        return data[off:off+n].split(b"\x00")[0].decode("latin-1", "replace").strip()
    memo = txt(0x58, 130)
    ylabel = txt(0xdb, 30)

    # data: float32 starting at 0x200
    data_off = 0x200
    vals = list(struct.unpack_from("<%df" % npts, data, data_off))

    # x axis: log-spaced from xfirst to xlast (flag 0x80 => log)
    logx = bool(flags & 0x80)
    rows = []
    if npts > 1:
        if logx and xfirst > 0 and xlast > 0:
            import math
            l0, l1 = math.log(xfirst), math.log(xlast)
            for i, v in enumerate(vals):
                x = math.exp(l0 + (l1 - l0) * i / (npts - 1))
                rows.append([x, v])
        else:
            for i, v in enumerate(vals):
                x = xfirst + (xlast - xfirst) * i / (npts - 1)
                rows.append([x, v])
    else:
        rows = [[xfirst, v] for v in vals]

    # trailing log text block
    tail = data[0x3b20:].decode("latin-1", "replace")
    log = {}
    for line in tail.replace("\x00", "\n").splitlines():
        if "=" in line:
            k, _, v = line.partition("=")
            log[k.strip()] = v.strip()

    return {
        "fields": {
            "flags": flags,
            "points": npts,
            "x_first": xfirst,
            "x_last": xlast,
            "y_first": yfirst,
            "y_last": ylast,
            "memo": memo,
            "ylabel": ylabel,
            "log": log,
        },
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "intensity"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, data_off + 4*npts, "samples"],
                  [0x3b20, len(data), "log"]],
    }
