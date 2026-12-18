import struct

def read(data: bytes) -> dict:
    neps = struct.unpack_from("<i", data, 0x0C)[0]
    rate = struct.unpack_from("<h", data, 0x216)[0]
    fadc = struct.unpack_from("<f", data, 0x26e)[0]
    isf = struct.unpack_from("<f", data, 0x428)[0]
    nentries = 0
    dblk = 0
    for i in range((0x200 - 0x4C) // 16):
        off = 0x4C + i * 16
        bi, ub, ne = struct.unpack_from("<III", data, off)
        if ub == 2 and ne > 0:
            dblk, nentries = bi, ne
    dbase = dblk * 512
    scale = fadc / (isf * float(1 << 15))
    nper = nentries // neps
    v = struct.unpack_from("<%dh" % nentries, data, dbase)
    name = data[0x144b:0x144b + 40].split(b'\x00')[0].decode('ascii', 'replace')
    rows = []
    for i in range(nper):
        rows.append([i / rate, v[i] * scale])
    return {
        "fields": {"protocol": name, "rate_hz": float(rate), "sweeps": neps, "scale": scale},
        "tables": {"signal": {"columns": ["time_s", "value_mV"], "rows": rows}},
        "spans": [[dbase, dbase + nentries * 2, "samples"]],
    }
