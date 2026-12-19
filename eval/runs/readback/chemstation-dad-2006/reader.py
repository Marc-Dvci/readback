import struct, re

def read(data: bytes) -> dict:
    fields = {}
    def cstr(off):
        e = data.find(b'\x00', off)
        return data[off:e].decode('latin-1','replace') if e>0 else ''
    fields['method'] = cstr(0xe5)
    fields['date'] = cstr(0xb3)
    fields['operator'] = cstr(0x95)
    fields['instrument'] = cstr(0x143)
    fields['version'] = cstr(0x164)
    fields['revision'] = cstr(0x196)
    sig = cstr(0x255)
    fields['signal'] = sig
    m = re.search(r'Sig=(\d+)', sig)
    if m: fields['wavelength'] = int(m.group(1))
    xmin = struct.unpack_from(">i", data, 0x11a)[0]
    xmax = struct.unpack_from(">i", data, 0x11e)[0]
    ymax = struct.unpack_from(">i", data, 0x122)[0]
    ymin = struct.unpack_from(">i", data, 0x126)[0]
    fields['x_min'] = xmin; fields['x_max'] = xmax
    fields['y_max_raw'] = ymax; fields['y_min_raw'] = ymin
    scale = struct.unpack_from(">d", data, 0x284)[0]
    fields['signal_scale'] = scale
    # delta decode
    vals=[]; prev=0; off=0x400
    while off < len(data)-1 and data[off]==0x10:
        cnt=data[off+1]; off+=2
        for _ in range(cnt):
            if off+2>len(data): break
            s=struct.unpack_from(">h",data,off)[0]; off+=2
            if s==-32768:
                prev=struct.unpack_from(">i",data,off)[0]; off+=4
            else: prev+=s
            vals.append(prev)
    n=len(vals)
    rows=[]
    for i,rv in enumerate(vals):
        x = (xmin + i*(xmax-xmin)/(n-1))/60000.0 if n>1 else xmin/60000.0
        rows.append([round(x,6), round(rv*scale,6)])
    return {"fields": fields,
            "tables": {"signal": {"columns": ["time_min","value"], "rows": rows}},
            "spans": [[0,0x300,"header"],[0x400,off,"signal_delta"]]}
