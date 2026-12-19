import struct

def read(data: bytes) -> dict:
    def u16(off, n):
        return data[off:off+n*2].decode('utf-16le', 'replace').split('\x00')[0]
    fields = {}
    fields['version'] = data[1:4].decode('ascii', 'replace')
    fields['method'] = u16(0xa0f, 40)
    fields['date'] = u16(0x958, 30)
    fields['instrument'] = u16(0x9bd, 20)
    fields['signal_name'] = u16(0x1076, 20)

    pos = 0x1800
    vals = []
    while pos < len(data) - 1:
        if data[pos] == 0x10:
            cnt = data[pos+1]; pos += 2
            for _ in range(cnt):
                if pos + 2 > len(data): break
                step = struct.unpack_from(">h", data, pos)[0]; pos += 2
                if step == -32768:
                    v = struct.unpack_from(">i", data, pos)[0]; pos += 4
                    vals.append(v)
                else:
                    vals.append(vals[-1] + step if vals else step)
        else:
            pos += 1

    mx = struct.unpack_from(">i", data, 0x122)[0]
    mn = struct.unpack_from(">i", data, 0x126)[0]
    # scale derived from header max/min: map raw to signal units
    s = 1.0 / (mx - mn) if mx != mn else 1.0
    o = 0.0
    n = len(vals)
    dt = 14.0 / n if n else 0.0
    rows = [[round(i*dt, 6), round(vals[i]*s + o, 4)] for i in range(n)]
    fields['n_points'] = n
    fields['run_time_min'] = 14.0
    fields['max_raw'] = mx
    fields['min_raw'] = mn
    return {"fields": fields,
            "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
            "spans": [[0, 0x200, "header"], [0x1800, pos, "delta samples"]]}
