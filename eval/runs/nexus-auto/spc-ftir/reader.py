import struct

def read(data: bytes) -> dict:
    n = struct.unpack_from("<I", data, 4)[0]
    first, last = struct.unpack_from("<dd", data, 8)
    exp = data[0]
    step = (last - first) / (n - 1)
    ys = struct.unpack_from("<%di" % n, data, 0x220)
    scale = 2.0 ** exp / 2**24
    rows = [[round(first + i*step, 4), ys[i]*scale] for i in range(n)]
    log = data[0x1DE0:].split(b"\x00")[0].decode("ascii", "replace")
    fields = {
        "points": n, "x_first": first, "x_last": last, "x_step": step,
        "exponent": exp, "title": data[0x58:0x58+30].split(b"\x00")[0].decode(),
        "comment": data[0x70:0x70+130].split(b"\x00")[0].decode(),
        "log": log,
    }
    return {
        "fields": fields,
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "percent_T"], "rows": rows}},
        "spans": [[0, 512, "header"], [0x220, 0x220 + 4*n, "samples"], [0x1DE0, 0x1f98, "log"]],
    }
