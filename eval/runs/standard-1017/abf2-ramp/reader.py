import struct

def read(data: bytes) -> dict:
    # ABF2 header
    n_episodes = struct.unpack_from("<I", data, 12)[0]
    rate = struct.unpack_from("<i", data, 0x216)[0]  # Hz
    adcr = struct.unpack_from("<f", data, 0x26e)[0]
    res = struct.unpack_from("<i", data, 0x276)[0]

    # ADC section (block 2): first channel entry
    adc = 2 * 512
    isf = struct.unpack_from("<f", data, adc + 40)[0]
    sg = struct.unpack_from("<f", data, adc + 48)[0]
    scale = adcr / res * isf * sg * 10000.0  # -> mV

    # Data section: block 13, 40000 int16 samples
    dstart = 13 * 512
    n = 40000
    raw = struct.unpack_from("<%dh" % n, data, dstart)
    per = n // n_episodes if n_episodes else n

    # protocol name
    proto = data[0x144b:0x144b + 40].split(b"\x00")[0].decode("ascii", "replace")
    if proto.endswith(".pro"):
        proto = proto[:-4]

    rows = []
    for i, r in enumerate(raw):
        sweep = i // per + 1
        t = (i % per) / rate
        rows.append([sweep, round(t, 6), r * scale])

    return {
        "fields": {
            "protocol": proto,
            "rate_hz": float(rate),
            "episodes": n_episodes,
            "samples_per_sweep": per,
            "scale_mv_per_count": scale,
        },
        "tables": {
            "signal": {
                "columns": ["sweep", "time_s", "value_mv"],
                "rows": rows,
            }
        },
        "spans": [[0, 512, "header"], [0x400, 0x480, "adc"], [dstart, dstart + n * 2, "samples"]],
    }
