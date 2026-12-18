import struct

def _str(off, ln):
    return data[off:off+ln].split(b"\x00")[0].decode("ascii", "replace").strip()

def read(data: bytes) -> dict:
    fields = {
        "magic": _str(5, 16), "sample_name": _str(0x95, 16),
        "acquired": _str(0xb3, 32), "instrument": _str(0xd1, 16),
        "method": _str(0xe5, 16), "software": _str(0x143, 32),
        "version": _str(0x164, 16), "firmware": _str(0x196, 32),
        "channel": _str(0x255, 32),
    }
    n = len(data)
    # locate data: contiguous 256-byte blocks where i2be series is smooth
    def rough(off):
        v = struct.unpack_from(">%dh" % 128, data, off)
        d = [abs(v[i+1]-v[i]) for i in range(127)]
        return (sum(d)/127) / 1000.0
    blocks = [b for b in range(0, n-256, 256) if rough(b) < 1.0]
    runs, cur = [], []
    for b in blocks:
        if cur and b == cur[-1]+256: cur.append(b)
        else:
            if cur: runs.append(cur)
            cur = [b]
    if cur: runs.append(cur)
    run = max(runs, key=len) if runs else [0x700]
    dstart, dend = run[0], min(run[-1]+256, n)
    npts = (dend-dstart)//2
    # header block just before data: find count, scale, interval
    hb = data[max(0, dstart-256):dstart]
    base = dstart-256
    count_off = None
    for o in range(0, len(hb)-4, 2):
        if struct.unpack_from("<I", hb, o)[0] == npts:
            count_off = base+o; break
    scale = 0.001
    for o in range(0, len(hb)-4, 2):
        f = struct.unpack_from("<f", hb, o)[0]
        if 1e-6 < abs(f) < 1.0:
            scale = f; break
    interval = 0.01  # minutes per point (fallback)
    if count_off is not None:
        for o in range(0, len(hb)-4, 2):
            a, b = struct.unpack_from("<II", hb, o)
            if 0 < b-a <= 10**7 and a < 10**7:
                unit = 1.0
                iv = (b-a)/npts
                if iv > 1000: unit = 60000.0  # ms -> min
                interval = iv/unit if iv/unit < 1.0 else interval
                break
    words = struct.unpack_from(">%dh" % npts, data, dstart)
    vals, acc = [], 0
    for w in words:
        acc += w
        vals.append(acc*scale)
    rows = [[round(i*interval, 4), vals[i]] for i in range(npts)]
    return {
        "fields": dict(fields, n_points=npts, data_start=dstart,
                       scale=scale, interval_min=interval,
                       count_offset=count_off),
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 256, "header"], [0x200, 0x400, "channel header"],
                  [dstart-256, dstart, "data header"], [dstart, dend, "samples"]],
    }
