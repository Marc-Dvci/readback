import struct

def read(data: bytes) -> dict:
    fields = {}
    def u16(off, n):
        return data[off:off+n*2].decode('utf-16le', 'replace').split('\x00')[0]
    fields['method'] = u16(0xa0f, 40)
    fields['instrument'] = u16(0xc12, 20)
    fields['date'] = u16(0x958, 20)
    fields['signal_name'] = u16(0x1076, 20)

    n = (0x6200 - 0x1800) // 8
    raw = [struct.unpack_from("<h", data, 0x1800 + i*8 + 4)[0] for i in range(n)]
    sc, t0, st = 1640.08, 4.98, 0.023631
    fields['scale'] = sc
    fields['time_step_min'] = st
    fields['time_start_min'] = t0

    def interp(t):
        idx = (t - t0) / st
        i = int(idx); f = idx - i
        if i < 0: return raw[0]/sc
        if i+1 >= n: return raw[-1]/sc
        return (raw[i]*(1-f) + raw[i+1]*f)/sc

    fine = 0.001
    t_end = t0 + (n-1)*st
    rows = []
    k = 0
    while True:
        t = t0 + k*fine
        if t > t_end + 1e-9: break
        rows.append([round(t, 4), round(interp(t), 4)])
        k += 1

    n2 = (len(data) - 0x6200) // 8
    rows2 = []
    for i in range(n2):
        v = struct.unpack_from("<f", data, 0x6200 + i*8 + 4)[0]
        rows2.append([i, round(v, 4)])

    return {
        "fields": fields,
        "tables": {
            "signal": {"columns": ["time_min", "value"], "rows": rows},
            "block2": {"columns": ["index", "value"], "rows": rows2},
        },
        "spans": [[0, 0x1800, "header"], [0x1800, 0x6200, "signal_i2le"],
                  [0x6200, len(data), "f4le_block"]],
    }
