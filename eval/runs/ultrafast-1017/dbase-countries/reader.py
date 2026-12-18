import struct

def read(data: bytes) -> dict:
    nrec = struct.unpack_from("<I", data, 4)[0]
    hlen = struct.unpack_from("<H", data, 8)[0]
    rlen = struct.unpack_from("<H", data, 10)[0]

    fields = []
    off = 32
    while off + 32 <= hlen and data[off] != 0x0D:
        name = data[off:off+11].split(b'\x00')[0].decode('latin-1')
        ftype = chr(data[off+11])
        flen = data[off+16]
        fdec = data[off+17]
        fields.append((name, ftype, flen, fdec))
        off += 32

    columns = [f[0] for f in fields]
    rows = []
    pos = hlen
    for _ in range(nrec):
        if pos + rlen > len(data):
            break
        rec = data[pos:pos+rlen]
        pos += rlen
        if rec[:1] == b'*':
            continue
        p = 1
        row = []
        for name, ftype, flen, fdec in fields:
            raw = rec[p:p+flen]
            p += flen
            if ftype in ('N', 'F'):
                s = raw.decode('latin-1').strip()
                if s == '':
                    row.append(None)
                else:
                    try:
                        row.append(float(s) if fdec else int(s))
                    except ValueError:
                        row.append(None)
            elif ftype == 'L':
                c = raw[:1].decode('latin-1').upper()
                row.append(True if c in 'YT' else False if c in 'FN' else None)
            else:
                row.append(raw.decode('latin-1').rstrip('\x00 ').strip())
        rows.append(row)

    return {
        "fields": {"record_count": nrec, "header_len": hlen,
                   "record_len": rlen, "field_count": len(fields)},
        "tables": {"records": {"columns": columns, "rows": rows}},
        "spans": [[0, 32, "dbf header"], [32, hlen, "field descriptors"],
                  [hlen, hlen + nrec * rlen, "records"]],
    }
