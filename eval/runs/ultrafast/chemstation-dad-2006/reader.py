import struct

def read(data: bytes) -> dict:
    fields = {}
    fields['method'] = data[0xe5:0xef].split(b'\x00')[0].decode('ascii','replace')
    fields['date'] = data[0xb3:0xc7].split(b'\x00')[0].decode('ascii','replace')
    fields['wavelength'] = struct.unpack_from('<h', data, 0x60f)[0]
    n = (len(data) - 0x404)//2
    raw = [struct.unpack_from('>h', data, 0x404 + i*2)[0] for i in range(n)]
    end = struct.unpack_from('<d', data, 0x11d)[0]
    step = end/(n-1)
    start = 0.004
    scale = 1.910/558.0
    fields['end_min'] = end
    fields['step'] = step
    rows = [[start + i*step, raw[i]*scale] for i in range(n)]
    return {"fields": fields, "tables": {"signal": {"columns": ["time_min","signal"], "rows": rows}}}
