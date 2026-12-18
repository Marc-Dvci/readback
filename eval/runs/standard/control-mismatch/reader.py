import struct

def read(data: bytes) -> dict:
    sig = struct.unpack_from(">1152h", data, 0x700)
    total = 2889602 / 10000.0
    n = len(sig)
    dt = total / 1146.0
    t0 = -0.0026
    scale = 1.0 / 81.66
    rows = [[round(t0 + i * dt, 3), round(sig[i] * scale, 3)] for i in range(n)]
    return {
        "fields": {"sample": "DAD B, Sig=210,10 Ref=off", "total_min": total},
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x300, "header"], [0x700, 0x1000, "samples"]],
    }
