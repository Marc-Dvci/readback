import struct

def read(data: bytes) -> dict:
    N = 8736
    s = struct.unpack_from("<%dd" % N, data, 0x1800)
    start = struct.unpack_from("<d", data, 0x1048)[0] / 655360.0
    step = struct.unpack_from("<f", data, 0x104c)[0] / N
    rows = [[i * step - start, s[i] / 7680.0] for i in range(N)]
    inst = data[0xc12:0xc60].decode("utf-16le", "replace").split("\x00")[0]
    return {
        "fields": {
            "method": data[0xa0f:0xa5b].decode("utf-16le", "replace").strip("\x00"),
            "instrument": inst,
            "run_length_min": struct.unpack_from("<f", data, 0x104c)[0],
        },
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, 0x12900, "signal"]],
    }
