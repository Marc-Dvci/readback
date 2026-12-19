import struct

def read(data: bytes) -> dict:
    def cstr(off):
        end = data.find(b'\x00', off)
        return data[off:end].decode('latin-1', 'replace')
    fields = {
        'magic': cstr(5), 'sample_name': cstr(0x95), 'date': cstr(0xb3),
        'instrument': cstr(0xd1), 'method': cstr(0xe5), 'software': cstr(0x143),
        'version': cstr(0x164), 'revision': cstr(0x196), 'signal': cstr(0x255),
    }
    start_raw = struct.unpack_from(">h", data, 0x11c)[0]
    step_raw = struct.unpack_from(">H", data, 0x11e)[0]
    num = struct.unpack_from(">H", data, 0x212)[0]   # 4000
    den = struct.unpack_from(">H", data, 0x214)[0]   # 10000
    off = 0x400
    vals = []
    prev = 0
    while off < len(data):
        cnt = data[off+1]
        off += 2
        for _ in range(cnt):
            if off+2 > len(data):
                break
            if data[off:off+2] == b'\x80\x00':
                prev = struct.unpack_from(">i", data, off+2)[0]
                off += 6
            else:
                prev += struct.unpack_from(">h", data, off)[0]
                off += 2
            vals.append(prev)
    start = start_raw / 1000.0 - step_raw / 63.0
    step = step_raw / 864.0
    scale = (num / den) / 980.0 if den else 1.0/2450.0
    fields['start_min'] = start
    rows = [[start + i*step, v*scale] for i, v in enumerate(vals)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x400, "header"], [0x400, len(data), "delta samples"]],
    }
