import struct

def read(data: bytes) -> dict:
    episodes = struct.unpack_from("<i", data, 0x10)[0]
    nch = struct.unpack_from("<h", data, 0x78)[0]
    sampint = struct.unpack_from("<f", data, 0x7a)[0]
    rate = 1e6 / (sampint * nch)
    adc_range = struct.unpack_from("<f", data, 0x86)[0]
    dataptr = struct.unpack_from("<i", data, 0x28)[0] * 512
    scale = adc_range / 2 ** 15
    synch_off = len(data) - 8 * episodes
    rows = []
    for s in range(episodes):
        start, length = struct.unpack_from("<ii", data, synch_off + 8 * s)
        npts = length // nch
        for i in range(npts):
            for c in range(nch):
                base = dataptr + (start + i * nch + c) * 2
                if base + 2 > len(data):
                    continue
                raw = struct.unpack_from("<h", data, base)[0]
                rows.append([s + 1, c, i / rate, raw * scale])
    return {
        "fields": {"sample_rate_hz": rate, "sweeps": episodes,
                   "adc_range": adc_range, "channels": nch,
                   "sample_interval_us": sampint, "scale_pa_per_count": scale,
                   "date": struct.unpack_from("<i", data, 0x14)[0],
                   "time": struct.unpack_from("<i", data, 0x18)[0],
                   "protocol": struct.unpack_from("<i", data, 0x1c)[0]},
        "tables": {"signal": {"columns": ["sweep", "channel", "time_s", "value_pa"], "rows": rows}},
        "spans": [[0, dataptr, "header"], [dataptr, synch_off, "samples"],
                  [synch_off, len(data), "synch"]],
    }
