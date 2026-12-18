import struct, re

def read(data: bytes) -> dict:
    def cstr(off, n):
        return data[off:off+n].split(b'\x00')[0].decode('latin-1','replace')
    method=cstr(0xe5,12); date=cstr(0xb3,22)
    m=re.search(r'Sig=(\d+)',cstr(0x255,40)); wl=int(m.group(1)) if m else None
    # 16-bit big-endian samples, first sample at 0x404
    series=[struct.unpack_from(">h",data,o)[0] for o in range(0x404,len(data)-1,2)]
    n=len(series)
    total=abs(struct.unpack_from("<f",data,0x206)[0])
    step=total/(n-1) if n>1 else 0.0
    rows=[[round(i*step,5),v] for i,v in enumerate(series)]
    return {"fields":{"method":method,"date":date,"wavelength":wl,"n_points":n,"run_time_min":round(total,4)},
            "tables":{"signal":{"columns":["time_min","value"],"rows":rows}},
            "spans":[[0,0x400,"header"],[0x400,len(data),"signal"]]}
