import struct

def read(data: bytes) -> dict:
    def sec(i):
        return struct.unpack_from("<iiq", data, 0x4c + i*16)
    sbi, sbytes, snum = sec(9)
    sbase = sbi*512
    raw = data[sbase:sbase+sbytes]
    strings = [s.decode("latin-1") for s in raw.split(b"\x00") if s]
    p = data[sec(0)[0]*512:]
    a = data[sec(1)[0]*512:]
    dbi, dbytes, dnum = sec(10)
    dbase = dbi*512
    rate = struct.unpack_from("<i", p, 0x16)[0]
    fISF = struct.unpack_from("<f", a, 40)[0]
    fSG = struct.unpack_from("<f", a, 48)[0]
    fPG = struct.unpack_from("<f", a, 28)[0]
    fADCRange = struct.unpack_from("<f", p, 0x6e)[0]
    scale = fADCRange / (32768 * fISF * fSG * fPG)
    episodes = struct.unpack_from("<i", data, 12)[0]
    nper = dnum // episodes if episodes else dnum
    vals = struct.unpack_from("<%dh" % dnum, data, dbase)
    rows = []
    for i in range(dnum):
        rows.append([round((i % nper)/rate, 6), round(vals[i]*scale, 4)])
    proto = ""
    for s in strings:
        if "continuous ramp" in s:
            proto = s.rsplit("\\", 1)[-1].replace(".pro", "")
            break
    return {
        "fields": {"sample_rate_hz": rate, "episodes": episodes,
                   "samples_per_episode": nper, "protocol": proto,
                   "scale_mV_per_count": scale},
        "tables": {"signal": {"columns": ["time_s", "value_mV"], "rows": rows}},
        "spans": [[0, 512, "header"], [sec(0)[0]*512, sec(0)[0]*512+512, "protocol"],
                  [sec(1)[0]*512, sec(1)[0]*512+128, "adc"],
                  [sbase, sbase+sbytes, "strings"],
                  [dbase, dbase+dnum*2, "samples"]],
    }
