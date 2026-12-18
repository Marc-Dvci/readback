import struct

def read(data: bytes) -> dict:
    nrec = struct.unpack_from("<I", data, 4)[0]
    hlen = struct.unpack_from("<H", data, 8)[0]
    rlen = struct.unpack_from("<H", data, 10)[0]

    fields = []
    off = 32
    while off < hlen and data[off] != 0x0D:
        name = data[off:off+11].split(b'\x00')[0].decode('latin1')
        ftype = chr(data[off+11])
        flen = data[off+16]
        fdec = data[off+17]
        fields.append((name, ftype, flen, fdec))
        off += 32

    def parse(raw, ftype, fdec):
        s = raw.decode('latin1').strip()
        if ftype in ('N', 'F'):
            if s == '':
                return None
            try:
                if fdec > 0:
                    return float(s)
                return int(s)
            except ValueError:
                return s
        return s

    rows = []
    pos = hlen
    for _ in range(nrec):
        if pos + rlen > len(data):
            break
        rec = data[pos:pos+rlen]
        pos += rlen
        if rec[:1] == b'*':
            continue
        vals = {}
        p = 1
        for name, ftype, flen, fdec in fields:
            vals[name] = parse(rec[p:p+flen], ftype, fdec)
            p += flen
        rows.append(vals)

    columns = [f[0] for f in fields]
    table_rows = [[r[c] for c in columns] for r in rows]

    return {
        "fields": {
            "record_count": nrec,
            "header_length": hlen,
            "record_length": rlen,
            "field_count": len(fields),
        },
        "tables": {
            "countries": {"columns": columns, "rows": table_rows},
        },
        "spans": [[0, hlen, "header"], [hlen, len(data), "records"]],
    }
