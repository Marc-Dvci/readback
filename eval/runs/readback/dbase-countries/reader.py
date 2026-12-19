import struct

def read(data: bytes) -> dict:
    nrec = struct.unpack_from("<I", data, 4)[0]
    hlen = struct.unpack_from("<H", data, 8)[0]
    rlen = struct.unpack_from("<H", data, 10)[0]
    off = 32
    fields = []
    while data[off] != 0x0D:
        name = data[off:off+11].split(b'\x00')[0].decode('latin1')
        typ = chr(data[off+11])
        flen = data[off+16]
        fdec = data[off+17]
        fields.append((name, typ, flen, fdec))
        off += 32
    # build column list
    cols = [f[0] for f in fields]
    rows = []
    pos = hlen
    for r in range(nrec):
        rec = data[pos:pos+rlen]
        pos += rlen
        if not rec or rec[0:1] == b'*':
            continue
        p = 1
        row = []
        for name, typ, flen, fdec in fields:
            raw = rec[p:p+flen]
            p += flen
            s = raw.decode('latin1').strip()
            if typ == 'N':
                if s == '' or s == '.':
                    row.append(None)
                else:
                    try:
                        v = float(s)
                        row.append(int(v) if fdec == 0 else v)
                    except ValueError:
                        row.append(None)
            else:
                row.append(s)
        rows.append(row)
    return {
        "fields": {"record_count": nrec, "header_length": hlen,
                   "record_length": rlen, "field_count": len(fields)},
        "tables": {"records": {"columns": cols, "rows": rows}},
        "spans": [[0, 32, "header"], [32, hlen, "field_descriptors"],
                  [hlen, hlen + nrec * rlen, "records"]],
    }
