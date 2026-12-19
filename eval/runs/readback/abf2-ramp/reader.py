import struct

def read(data: bytes) -> dict:
    rate = struct.unpack_from("<i", data, 0x216)[0]
    adc = 0x400
    rng = struct.unpack_from("<f", data, adc+0x38)[0]
    res = struct.unpack_from("<f", data, adc+0x28)[0]
    scale = rng / (2**14) * res * 10
    # strings section at 0x1400: path at 0x1434
    end = data.index(b"\x00", 0x1434)
    path = data[0x1434:end].decode("latin-1")
    proto = path.rsplit("\\", 1)[-1]
    if proto.lower().endswith(".pro"):
        proto = proto[:-4]
    d0 = 0x1a00
    nsamp = 40000
    rows = []
    for i in range(nsamp):
        raw = struct.unpack_from("<h", data, d0 + i*2)[0]
        rows.append([i / rate, raw * scale])
    return {
        "fields": {"sample_rate_hz": rate, "adc_range": rng,
                   "adc_resolution": res, "scale": scale,
                   "protocol": proto, "protocol_path": path},
        "tables": {"signal": {"columns": ["time_s", "value_mV"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x400, "protocol"],
                  [0x400, 0x480, "adc"], [0x1400, 0x1500, "strings"],
                  [0x1a00, 0x1a00+nsamp*2, "samples"]],
    }
