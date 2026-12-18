import struct, re

def read(data: bytes) -> dict:
    def cstr(off):
        n = data[off]
        return data[off+1:off+1+n].decode("ascii", "replace")

    title = cstr(0x227)
    m = re.search(r"Sig=(\d+)", title)
    fields = {
        "magic": cstr(4), "sample_name": cstr(0x94), "date_time": cstr(0xb2),
        "detector_id": cstr(0xd0), "method": cstr(0xe4), "software": cstr(0x142),
        "version": cstr(0x163), "firmware": cstr(0x195), "signal_title": title,
        "wavelength_nm": int(m.group(1)) if m else None,
    }

    off = 0x400; pts = []
    while off < len(data) - 1:
        h = struct.unpack_from(">H", data, off)[0]
        if h == 0x8000:
            pts.append(struct.unpack_from(">i", data, off+2)[0]); off += 6
        elif h >> 8 == 0x10:
            n = h & 0xff; off += 2
            for _ in range(n):
                w = struct.unpack_from(">H", data, off)[0]
                if w == 0x8000:
                    pts.append(struct.unpack_from(">i", data, off+2)[0]); off += 6
                else:
                    pts.append(struct.unpack_from(">h", data, off)[0]); off += 2
        else:
            pts.append(struct.unpack_from(">h", data, off)[0]); off += 2

    dt_min = 0.4 / 60.0  # provisional: 4000 ms per point (header 0x210)
    rows = [[round(i * dt_min, 4), v] for i, v in enumerate(pts)]
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x400, "header"], [0x400, len(data), "samples"]],
    }
