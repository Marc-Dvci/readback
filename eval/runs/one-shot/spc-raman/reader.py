import struct

def _txt(b):
    return b.split(b"\x00")[0].decode("latin-1", "replace").strip()

def read(data: bytes) -> dict:
    ftflgs = data[0]
    fversn = data[1]
    fexper = data[2]
    fnpts = struct.unpack_from("<i", data, 0x04)[0]
    ffirst = struct.unpack_from("<d", data, 0x08)[0]
    flast = struct.unpack_from("<d", data, 0x10)[0]
    fnsub = struct.unpack_from("<i", data, 0x18)[0]
    fxtype = struct.unpack_from("<i", data, 0x1C)[0]
    fytype = struct.unpack_from("<i", data, 0x20)[0]
    fcmnt = _txt(data[0xAC:0xAC + 130])
    fcatx = _txt(data[0x1C4:0x1C4 + 30])
    fcaty = _txt(data[0x1E2:0x1E2 + 30])
    flogoff = struct.unpack_from("<i", data[0x200 - 0x200 + 0x200)[0] if False else 0
    # log block offset (flogoff) lives at 0x200 in the 512-byte header
    flogoff = struct.unpack_from("<i", data, 0x200)[0] if len(data) >= 0x204 else 0

    # Y values: single precision (TSPREC) -> 4 bytes each, starting after 512-byte header
    yoff = 0x200
    n = fnpts
    ys = list(struct.unpack_from("<%df" % n, data, yoff))

    # X axis: linear from ffirst to flast
    if n > 1:
        step = (flast - ffirst) / (n - 1)
    else:
        step = 0.0
    rows = []
    for i in range(n):
        x = ffirst + i * step
        rows.append([x, ys[i]])

    # trailing text key=value block
    tail = data[0x3b00:]
    kv = {}
    for m in __import__("re").finditer(rb"([A-Z]+)=\s*([^\x00]+)", tail):
        kv[m.group(1).decode()] = m.group(2).decode("latin-1").strip()

    fields = {
        "ftflgs": ftflgs, "fversn": fversn, "fexper": fexper,
        "fnpts": fnpts, "ffirst": ffirst, "flast": flast,
        "fnsub": fnsub, "fxtype": fxtype, "fytype": fytype,
        "fcmnt": fcmnt, "fcatx": fcatx, "fcaty": fcaty,
        "flogoff": flogoff,
    }
    fields.update(kv)

    return {
        "fields": fields,
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "intensity"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x200 + 4 * n, "y_values"],
                  [0x3b00, len(data), "log_text"]],
    }
