import struct

def read(data: bytes) -> dict:
    def txt(off, n):
        return data[off:off+n].split(b'\x00')[0].decode('latin-1')
    method = txt(0xe5, 11)
    date = txt(0xb3, 20)
    wavelength = struct.unpack_from('<h', data, 0x60f)[0]
    n = (0xfc0 - 0x404) // 2
    raw = list(struct.unpack_from('>%dh' % n, data, 0x404))
    vals = [v for v in raw if v != 4121]
    start = struct.unpack_from('>i', data, 0x11e)[0]
    end = struct.unpack_from('>i', data, 0x122)[0]
    N = len(vals)
    # time axis: start/end in 1/10000 min units
    a = (end - start) / N / 10000.0
    b = start / 10000.0
    # signal scale: full-scale int16 maps to a stored full-scale value
    k = 1.0 / 32768.0 * 1000.0
    rows = [[round(a*i + b, 4), round(v * k, 3)] for i, v in enumerate(vals)]
    return {
        "fields": {"method": method, "date": date, "wavelength": wavelength},
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x300, "header"], [0x404, 0xfc0, "signal"]],
    }
