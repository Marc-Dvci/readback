import struct

def read(data: bytes) -> dict:
    nrec = struct.unpack_from("<I", data, 4)[0]
    hlen = struct.unpack_from("<H", data, 8)[0]
    rlen = struct.unpack_from("<H", data, 10)[0]

    fields = []
    off = 32
    while off + 32 <= len(data) and data[off] != 0x0D:
        name = data[off:off+11].split(b'\x00')[0].decode('latin1')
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
                s = raw.decode('latin1').strip()
                if s == '':
                    row.append(None)
                elif fdec:
                    row.append(float(s))
                else:
                    row.append(int(s))
            elif ftype == 'L':
                c = raw[:1].decode('latin1')
                row.append(True if c in 'YyTt' else False if c in 'NnFf' else None)
            else:
                row.append(raw.decode('latin1').rstrip('\x00 ').strip())
        rows.append(row)

    return {
        "fields": {"record_count": nrec, "header_length": hlen,
                   "record_length": rlen, "field_count": len(fields)},
        "tables": {"records": {"columns": columns, "rows": rows}},
        "spans": [[0, 32, "dbf_header"], [32, hlen, "field_descriptors"],
                  [hlen, hlen + nrec * rlen, "records"]],
    }
