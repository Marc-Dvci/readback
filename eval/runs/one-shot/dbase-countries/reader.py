import struct

def read(data: bytes) -> dict:
    version = data[0]
    yy, mm, dd = data[1], data[2], data[3]
    num_records = struct.unpack_from("<I", data, 4)[0]
    header_len = struct.unpack_from("<H", data, 8)[0]
    record_len = struct.unpack_from("<H", data, 10)[0]
    lang = data[29]

    descs = []
    pos = 32
    while pos + 32 <= len(data) and data[pos] != 0x0D:
        name = data[pos:pos+11].split(b"\x00")[0].decode("ascii", "replace").strip()
        ftype = chr(data[pos+11])
        flen = data[pos+16]
        fdec = data[pos+17]
        descs.append((name, ftype, flen, fdec))
        pos += 32

    columns = [d[0] for d in descs]
    rows = []
    for i in range(num_records):
        off = header_len + i * record_len
        if off + record_len > len(data):
            break
        rec = data[off:off+record_len]
        p = 1
        row = []
        for name, ftype, flen, fdec in descs:
            raw = rec[p:p+flen]
            p += flen
            if ftype in ("C", "M"):
                val = raw.decode("latin-1").rstrip(" \x00")
            elif ftype in ("N", "F"):
                s = raw.decode("ascii", "replace").strip()
                if not s or s == ".":
                    val = None
                else:
                    try:
                        val = float(s) if (fdec > 0 or "." in s or "e" in s.lower()) else int(s)
                    except ValueError:
                        val = s
            elif ftype == "L":
                c = raw[:1].decode("ascii", "replace").upper()
                val = True if c in ("T", "Y") else (False if c in ("F", "N") else None)
            elif ftype == "D":
                s = raw.decode("ascii", "replace").strip()
                val = f"{s[0:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 and s.isdigit() else s
            elif ftype == "I":
                val = struct.unpack_from("<i", raw + b"\x00"*4, 0)[0]
            else:
                val = raw.decode("latin-1").rstrip(" \x00")
            row.append(val)
        rows.append(row)

    return {
        "fields": {
            "version": version,
            "last_update": f"{1900+yy:04d}-{mm:02d}-{dd:02d}",
            "record_count": num_records,
            "header_length": header_len,
            "record_length": record_len,
            "language_driver": lang,
            "field_count": len(descs),
        },
        "tables": {
            "records": {"columns": columns, "rows": rows}
        },
        "spans": [
            [0, 32, "header"],
            [32, header_len, "field_descriptors"],
            [header_len, header_len + num_records * record_len, "records"],
        ],
    }
