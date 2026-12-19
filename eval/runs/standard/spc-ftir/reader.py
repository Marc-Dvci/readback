import struct

def read(data: bytes) -> dict:
    count = struct.unpack_from("<I", data, 4)[0]
    a = struct.unpack_from("<I", data, 0x1c)[0]
    b = struct.unpack_from("<I", data, 0x20)[0]
    x_start = a / 10.0
    x_end = b / 1e6
    step = (x_end - x_start) / (count - 1) if count > 1 else 0.0
    rows = []
    for i in range(count):
        v = struct.unpack_from("<i", data, 0x220 + i * 4)[0] / 1.6e7
        rows.append([x_start + i * step, v])
    return {
        "fields": {"count": count, "x_start": x_start, "x_end": x_end,
                   "title": data[0x58:0x6e].split(b"\x00")[0].decode("latin1")},
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "transmittance"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x1de0, "samples"], [0x1e20, len(data), "text"]],
    }
