import struct

def read(data: bytes) -> dict:
    count = struct.unpack_from("<I", data, 4)[0]
    x_start = struct.unpack_from("<d", data, 0x8)[0]
    x_end = struct.unpack_from("<d", data, 0x10)[0]
    step = (x_end - x_start) / (count - 1) if count > 1 else 0.0
    rows = []
    for i in range(count):
        raw = struct.unpack_from("<i", data, 0x220 + i * 4)[0]
        rows.append([x_start + i * step, raw / 2**24])
    return {
        "fields": {
            "count": count,
            "x_start_cm-1": x_start,
            "x_end_cm-1": x_end,
            "step_cm-1": step,
        },
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "transmittance_pct"], "rows": rows}},
        "spans": [[0, 0x220, "header"], [0x220, 0x1de0, "spectrum"], [0x1de0, len(data), "footer"]],
    }
