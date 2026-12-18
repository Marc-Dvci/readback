import struct, array

def read(data: bytes) -> dict:
    npts = struct.unpack_from("<I", data, 4)[0]
    a = array.array('I'); a.frombytes(data[0x200:0x200+npts*4])
    y = [v/2**24 for v in a]
    x0, dx = 4016.0, -2.0
    rows = [[x0+dx*i, y[i]] for i in range(npts)]
    # header text fields
    fields = {"npts": npts, "x_start": x0, "x_step": dx, "y_scale": 1.0/2**24}
    # parse trailing text key=value
    tail = data[0x1e00:].decode('latin-1', 'replace')
    for line in tail.split('\r\n'):
        if '=' in line:
            k,v = line.split('=',1)
            fields[k.strip()] = v.strip()
    return {
        "fields": fields,
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1","transmittance_pct"], "rows": rows}},
        "spans": [[0,0x200,"header"],[0x200,0x200+npts*4,"samples"],[0x1e00,len(data),"text"]],
    }
