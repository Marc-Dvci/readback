import struct, datetime


def _conv(raw, ftype, fdec):
    if ftype in ("C", "c"):
        return raw.split(b"\x00")[0].decode("latin-1").strip()
    if ftype in ("N", "n", "F", "f"):
        s = raw.decode("latin-1").replace("\x00", "").strip()
        if not s or s in ("*", ".", "-"):
            return None
        try:
            v = float(s)
        except ValueError:
            return None
        if fdec == 0 and "." not in s and "e" not in s.lower():
            return int(v)
        return v
    if ftype in ("L", "l"):
        c = raw[:1].decode("latin-1").upper()
        if c in ("T", "Y"):
            return True
        if c in ("F", "N"):
            return False
        return None
    if ftype in ("D", "d"):
        s = raw.decode("latin-1").strip()
        if len(s) == 8 and s.isdigit():
            return "%s-%s-%s" % (s[0:4], s[4:6], s[6:8])
        return s or None
    if ftype in ("I", "i") and len(raw) >= 4:
        return struct.unpack_from("<i", raw, 0)[0]
    return raw.split(b"\x00")[0].decode("latin-1").strip()


def read(data: bytes) -> dict:
    n = len(data)
    version = data[0]
    yy, mm, dd = data[1], data[2], data[3]
    year = 1900 + yy if yy >= 70 else 2000 + yy
    try:
        last_update = datetime.date(year, mm, dd).isoformat()
    except Exception:
        last_update = "%04d-%02d-%02d" % (year, mm, dd)
    nrec = struct.unpack_from("<I", data, 4)[0]
    hlen = struct.unpack_from("<H", data, 8)[0]
    rlen = struct.unpack_from("<H", data, 10)[0]

    descs = []
    o = 32
    while o + 32 <= min(hlen, n) and data[o] != 0x0D:
        name = data[o:o + 11].split(b"\x00")[0].decode("latin-1").strip()
        ftype = chr(data[o + 11])
        flen = data[o + 16]
        fdec = data[o + 17]
        descs.append((name, ftype, flen, fdec))
        o += 32

    # byte offsets of each field inside a record
    offs, pos = [], 1
    for (name, ftype, flen, fdec) in descs:
        offs.append(pos)
        pos += flen

    rows = []
    start = hlen
    for i in range(nrec):
        base = start + i * rlen
        if base + rlen > n:
            break
        rec = data[base:base + rlen]
        row = {}
        for (name, ftype, flen, fdec), fo in zip(descs, offs):
            row[name] = _conv(rec[fo:fo + flen], ftype, fdec)
        rows.append(row)

    names = [d[0] for d in descs]

    def pick(*cands):
        for c in cands:
            for nm in names:
                if nm.upper() == c:
                    return nm
        return None

    sov = pick("SOVEREIGNT", "SOVEREIGNTY", "ADMIN", "ADMIN")
    con = pick("CONTINENT")
    pop = pick("POP_EST", "POPULATION")

    key_rows = []
    for r in rows:
        key_rows.append([r.get(sov), r.get(con), r.get(pop)] if (sov and con and pop) else [])

    tables = {
        "countries": {"columns": ["sovereignty", "continent", "population"],
                      "rows": key_rows},
        "records": {"columns": names,
                    "rows": [[r.get(nm) for nm in names] for r in rows]},
    }

    fields = {
        "version": version,
        "last_update": last_update,
        "record_count": nrec,
        "header_length": hlen,
        "record_length": rlen,
        "field_count": len(descs),
        "field_names": ", ".join(names),
    }

    spans = [[0, hlen, "dBase header and field descriptors"],
             [hlen, hlen + len(rows) * rlen, "records"]]
    if hlen + len(rows) * rlen < n:
        spans.append([hlen + len(rows) * rlen, n, "trailer"])

    return {"fields": fields, "tables": tables, "spans": spans}
