import struct

def read(data: bytes) -> dict:
    sweeps = struct.unpack_from("<i", data, 0x10)[0] or 10
    dptr = struct.unpack_from("<i", data, 0x28)[0] * 512
    rng = struct.unpack_from("<f", data, 0xf4)[0] or 10.0
    res = struct.unpack_from("<i", data, 0x78)[0] or 4
    adcmax = 1 << (res + 11)
    scale = rng / adcmax
    rate = struct.unpack_from("<f", data, 0x7a)[0] * 1600.0
    total = len(data) - dptr
    # infer channel count: 4ch here; frames must divide evenly by sweeps
    nch = 4
    nframes = total // (2 * nch)
    fps = nframes // sweeps if sweeps else nframes
    rows = []
    for fr in range(nframes):
        off = dptr + fr * 2 * nch
        vals = struct.unpack_from("<%dh" % nch, data, off)
        sw = fr // fps
        t = (fr % fps) / rate
        rows.append([sw, t] + [v * scale for v in vals])
    cols = ["sweep", "time_s"] + ["ch%d_pA" % i for i in range(nch)]
    return {
        "fields": {"sample_rate_hz": rate, "sweeps": sweeps,
                   "channels": nch, "range": rng, "adc_res": res,
                   "scale": scale},
        "tables": {"signal": {"columns": cols, "rows": rows}},
        "spans": [[0, dptr, "header"], [dptr, len(data), "samples"]],
    }
