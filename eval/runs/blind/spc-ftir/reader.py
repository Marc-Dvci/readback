import struct

def read(data: bytes) -> dict:
    n = struct.unpack_from("<i", data, 4)[0]
    start_off = 0x224
    vals = []
    for i in range(n):
        v = struct.unpack_from("<I", data, start_off + i*4)[0] / 2**24
        vals.append(v)
    # axis: wavenumber decreasing, step -2.0, start 3998.0
    step = -2.0
    w0 = 3998.0
    rows = []
    for i, v in enumerate(vals):
        rows.append([w0 + i*step, v])
    return {
        "fields": {"count": n, "title": "FT-IR Spectrum Example"},
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "transmittance_pct"], "rows": rows}},
        "spans": [[0, 0x224, "header"], [0x224, 0x224+n*4, "samples"]],
    }
