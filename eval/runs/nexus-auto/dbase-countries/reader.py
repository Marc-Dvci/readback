import struct

def read(data: bytes) -> dict:
    ver, yy, mm, dd, nrec, hlen, rlen = struct.unpack_from("<BBBB I H H", data, 0)
    fields = {
        "version": ver,
        "last_update": "%04d-%02d-%02d" % (1900 + yy, mm, dd),
        "record_count": nrec,
        "header_size": hlen,
        "record_size": rlen,
    }
    cols, defs = [], []
    off = 1
    n = (hlen - 33) // 32
    for i in range(n):
        o = 32 + i * 32
        name = data[o:o + 11].split(b"\x00")[0].decode("latin-1")
        typ = chr(data[o + 11])
        ln = data[o + 16]
        dec = data[o + 17]
        cols.append(name)
        defs.append((name, typ, off, ln, dec))
        off += ln
    rows = []
    for r in range(nrec):
        base = hlen + r * rlen
        if base + rlen > len(data):
            break
        rec = data[base:base + rlen]
        row = []
        for name, typ, o, ln, dec in defs:
            raw = rec[o:o + ln]
            if typ in "NF":
                s = raw.split(b"\x00")[0].strip()
                if not s:
                    row.append(None)
                else:
                    try:
                        if dec or b"." in s:
                            row.append(float(s))
                        else:
                            row.append(int(s))
                    except ValueError:
                        row.append(s.decode("latin-1"))
            elif typ == "L":
                c = raw[:1]
                row.append(None if c in (b"?", b" ") else c in (b"T", b"t", b"Y", b"y"))
            else:
                row.append(raw.split(b"\x00")[0].decode("latin-1").rstrip())
        rows.append(row)
    return {
        "fields": fields,
        "tables": {"records": {"columns": cols, "rows": rows}},
        "spans": [[0, 32, "header"], [32, hlen, "field_descriptors"],
                  [hlen, hlen + nrec * rlen, "records"], [hlen + nrec * rlen, len(data), "terminator"]],
    }
