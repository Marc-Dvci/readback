import struct

def read(data: bytes) -> dict:
    nrec = struct.unpack_from("<I", data, 4)[0]
    hlen = struct.unpack_from("<H", data, 8)[0]
    rlen = struct.unpack_from("<H", data, 10)[0]
    yy, mm, dd = data[1], data[2], data[3]
    year = 2000 + yy if yy < 70 else 1900 + yy

    fields = []
    off = 32
    while off + 32 <= hlen and data[off] != 0x0D:
        name = data[off:off + 11].split(b"\x00")[0].decode("latin-1").strip()
        ftype = chr(data[off + 11])
        flen = data[off + 16]
        fdec = data[off + 17]
        fields.append((name, ftype, flen, fdec))
        off += 32

    columns = [f[0] for f in fields]
    rows = []
    pos = hlen
    for _ in range(nrec):
        rec = data[pos:pos + rlen]
        pos += rlen
        if len(rec) < rlen:
            break
        p = 1
        row = []
        for name, ftype, flen, fdec in fields:
            raw = rec[p:p + flen]
            p += flen
            if ftype in ("N", "F"):
                s = raw.decode("latin-1").strip()
                if s == "" or set(s) == {"*"}:
                    row.append(None)
                else:
                    try:
                        v = float(s)
                        row.append(int(v) if fdec == 0 else v)
                    except ValueError:
                        row.append(s)
            elif ftype == "L":
                c = raw[:1].decode("latin-1").upper()
                row.append(True if c in ("T", "Y") else False if c in ("F", "N") else None)
            elif ftype == "D":
                s = raw.decode("latin-1").strip()
                row.append(s if s else None)
            else:
                row.append(raw.decode("latin-1").rstrip("\x00 ").strip())
        rows.append(row)

    # Focused table: sovereignty, continent, population
    idx = {c.upper(): i for i, c in enumerate(columns)}
    sov = idx.get("SOVEREIGNT")
    con = idx.get("CONTINENT")
    pop = idx.get("POP_EST")
    focus_cols, focus_rows = [], []
    if sov is not None and con is not None and pop is not None:
        focus_cols = ["sovereignty", "continent", "population"]
        focus_rows = [[r[sov], r[con], r[pop]] for r in rows]

    return {
        "fields": {
            "record_count": nrec,
            "header_length": hlen,
            "record_length": rlen,
            "field_count": len(fields),
            "last_update": "%04d-%02d-%02d" % (year, mm, dd),
        },
        "tables": {
            "records": {"columns": columns, "rows": rows},
            "countries": {"columns": focus_cols, "rows": focus_rows},
        },
        "spans": [
            [0, 32, "header"],
            [32, hlen, "field descriptors"],
            [hlen, len(data), "records"],
        ],
    }
