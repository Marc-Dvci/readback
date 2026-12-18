import struct

def read(data: bytes) -> dict:
    fields = {}
    def u16(off, n):
        return data[off:off+n*2].decode('utf-16le', 'replace').split('\x00')[0]
    fields['method'] = u16(0xa0f, 40)
    fields['instrument'] = u16(0xc12, 20)
    fields['date'] = u16(0x958, 20)
    fields['signal_name'] = u16(0x1076, 20)
    n = (len(data) - 0x6200) // 8
    sig = [struct.unpack_from("<d", data, 0x6200 + i*8)[0] for i in range(n)]
    rows = []
    for i in range(n):
        rows.append([round(i * 0.15, 4), sig[i]])
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x6200, len(data), "signal"]],
    }
