import struct

def read(data: bytes) -> dict:
    nrec = struct.unpack_from("<I", data, 4)[0]
    hlen = struct.unpack_from("<H", data, 8)[0]
    rlen = struct.unpack_from("<H", data, 10)[0]
    fields = []
    off = 32
    while data[off] != 0x0d:
        name = data[off:off+11].split(b'\x00')[0].decode('latin1')
        ftype = chr(data[off+11])
        flen = data[off+16]
        fdec = data[off+17]
        fields.append((name, ftype, flen, fdec))
        off += 32

    def parse_val(raw, ftype, fdec):
        if ftype in ('C', 'M'):
            return raw.decode('latin1').rstrip('\x00').strip()
        s = raw.decode('latin1').strip()
        if s == '' or s == '*':
            return None
        try:
            if fdec:
                return float(s)
            return int(s)
        except ValueError:
            try:
                return float(s)
            except ValueError:
                return s

    rows = []
    pos = hlen
    for i in range(nrec):
        rec = data[pos:pos+rlen]
        if len(rec) < rlen:
            break
        pos += rlen
        if rec[0:1] == b'*':
            continue
        p = 1
        row = {}
        for name, ftype, flen, fdec in fields:
            raw = rec[p:p+flen]
            p += flen
            row[name] = parse_val(raw, ftype, fdec)
        rows.append(row)

    columns = [f[0] for f in fields]
    table_rows = [[r[c] for c in columns] for r in rows]

    return {
        "fields": {"record_count": nrec, "header_length": hlen, "record_length": rlen, "field_count": len(fields)},
        "tables": {"records": {"columns": columns, "rows": table_rows}},
        "spans": [[0, hlen, "header"], [hlen, hlen + nrec*rlen, "records"]],
    }
