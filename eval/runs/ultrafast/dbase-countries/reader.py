import struct

def read(data: bytes) -> dict:
    nrec = struct.unpack_from("<I", data, 4)[0]
    hlen = struct.unpack_from("<H", data, 8)[0]
    rlen = struct.unpack_from("<H", data, 10)[0]
    # parse field descriptors
    off = 0x20
    fields = []
    while data[off] != 0x0D:
        name = data[off:off+11].split(b'\x00')[0].decode('latin1')
        ftype = chr(data[off+11])
        flen = data[off+16]
        fdec = data[off+17]
        fields.append((name, ftype, flen, fdec))
        off += 32
    # build rows
    rows = []
    pos = hlen
    for _ in range(nrec):
        rec = data[pos:pos+rlen]
        pos += rlen
        if not rec or rec[0:1] == b'*':
            continue
        p = 1
        row = {}
        for name, ftype, flen, fdec in fields:
            raw = rec[p:p+flen]
            p += flen
            if ftype == 'C':
                val = raw.split(b'\x00')[0].decode('latin1').rstrip()
            elif ftype in ('N', 'F'):
                s = raw.decode('latin1').strip()
                if s == '':
                    val = None
                else:
                    try:
                        val = float(s) if fdec else int(s)
                    except ValueError:
                        val = None
            elif ftype == 'L':
                c = raw[:1].decode('latin1')
                val = True if c in 'YyTt' else False if c in 'NnFf' else None
            elif ftype == 'D':
                val = raw.decode('latin1').strip()
            else:
                val = raw.decode('latin1').strip()
            row[name] = val
        rows.append(row)
    columns = [f[0] for f in fields]
    table_rows = [[r[c] for c in columns] for r in rows]
    return {
        "fields": {"record_count": nrec, "header_length": hlen, "record_length": rlen},
        "tables": {"records": {"columns": columns, "rows": table_rows}},
        "spans": [[0, hlen, "header"], [hlen, len(data), "records"]],
    }
