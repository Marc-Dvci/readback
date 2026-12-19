import struct

def read(data: bytes) -> dict:
    npts = struct.unpack_from("<I", data, 4)[0]
    x0 = struct.unpack_from("<d", data, 0x08)[0]
    x1 = struct.unpack_from("<d", data, 0x10)[0]
    step = (x0 - x1) / (npts - 1)
    start = 0x222
    rows = []
    for k in range(npts):
        v = struct.unpack_from("<h", data, start + 4*k)[0]
        rows.append([x0 - step * k, v / 256.0])
    return {
        "fields": {"points": npts, "x_start": x0, "x_end": x1, "step": step},
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "transmittance_pct"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x222, "pad"], [0x222, 0x222 + 4*npts, "samples"]],
    }
