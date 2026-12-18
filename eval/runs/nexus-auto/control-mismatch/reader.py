import struct

def read(data: bytes) -> dict:
    def txt(off, ln):
        return data[off:off+ln].split(b"\x00")[0].decode("ascii", "replace").strip()
    fields = {
        "magic": txt(0x5, 12), "sample_name": txt(0x95, 20),
        "acq_datetime": txt(0xb3, 32), "instrument": txt(0xd1, 10),
        "method": txt(0xe5, 16), "software": txt(0x143, 24),
        "version": txt(0x164, 10), "firmware": txt(0x196, 24),
        "signal_desc": txt(0x255, 32),
    }
    n = (len(data)-0x400)//2
    vals = list(struct.unpack_from(">"+str(n)+"h", data, 0x400))
    stream, i = [], 0
    while i < len(vals):
        v = vals[i]
        if v == -32768 and i+2 < len(vals):
            stream.append((vals[i+1] << 16) | (vals[i+2] & 0xffff))
            i += 3
        elif v == 4121:
            i += 1
        else:
            stream.append(v)
            i += 1
    dt = 0.32/60  # minutes per sample
    rows = [[round(k*dt, 4), stream[k]] for k in range(len(stream))]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x400, "header"], [0x400, 0x1040, "data stream"]],
    }
