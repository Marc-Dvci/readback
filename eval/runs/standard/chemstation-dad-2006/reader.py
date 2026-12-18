import struct, re

def read(data: bytes) -> dict:
    def cstr(off, n):
        return data[off:off+n].split(b'\x00')[0].decode('latin-1')
    method = cstr(0xe5, 20); date = cstr(0xb3, 24)
    m = re.search(rb'Sig=(\d+)', data[0x250:0x280])
    wl = int(m.group(1)) if m else None
    full = struct.unpack_from(">H", data, 0x20c)[0]
    minv = struct.unpack_from(">H", data, 0x212)[0]
    scale = full / 10.0
    offset = -minv / scale
    vals = [struct.unpack_from(">h", data, 0x400 + 2*i)[0] for i in range((len(data)-0x400)//2)]
    out=[]; i=0
    while i < len(vals):
        if vals[i]==-32768 and i+2 < len(vals):
            out.append(struct.unpack_from(">i", data, 0x400+2*i+2)[0]); i+=3
        else:
            out.append(vals[i]); i+=1
    N=len(out)
    t0 = struct.unpack_from(">H", data, 0x210)[0] / 9428.0
    tend = struct.unpack_from(">H", data, 0x214)[0] / 1000.0
    step = (tend - t0) / N
    rows=[[round(t0+j*step,4), round(out[j]/scale+offset,4)] for j in range(N)]
    return {"fields":{"method":method,"date":date,"wavelength":wl},
            "tables":{"signal":{"columns":["time_min","value"],"rows":rows}},
            "spans":[[0,0x400,"header"],[0x400,len(data),"signal"]]}
