import struct

def read(data: bytes) -> dict:
    nrec = struct.unpack_from("<I", data, 4)[0]
    hlen = struct.unpack_from("<H", data, 8)[0]
    rlen = struct.unpack_from("<H", data, 10)[0]
    # field descriptors
    fields_def = []
    off = 32
    while data[off] != 0x0D:
        name = data[off:off+11].split(b'\0')[0].decode('latin1')
        ftype = chr(data[off+11])
        flen = data[off+16]
        fdec = data[off+17]
        fields_def.append((name, ftype, flen, fdec))
        off += 32
    # records
    rows = []
    rec_off = hlen
    for i in range(nrec):
        base = rec_off + i * rlen
        if base >= len(data):
            break
        p = base + 1  # skip deletion flag
        rec = {}
        for name, ftype, flen, fdec in fields_def:
            raw = data[p:p+flen]
            p += flen
            if ftype == 'C':
                rec[name] = raw.split(b'\0')[0].decode('latin1').rstrip()
            elif ftype in ('N', 'F'):
                s = raw.decode('latin1').strip()
                if s == '':
                    rec[name] = None
                else:
                    try:
                        rec[name] = float(s) if fdec else int(s)
                    except ValueError:
                        rec[name] = None
            elif ftype == 'L':
                rec[name] = raw.decode('latin1').strip()
            else:
                rec[name] = raw.decode('latin1').strip()
        rows.append(rec)
    # build table with key columns
    cols = ["SOVEREIGNT", "CONTINENT", "POP_EST"]
    table_rows = [[r.get(c) for c in cols] for r in rows]
    return {
        "fields": {"record_count": nrec, "header_len": hlen, "record_len": rlen,
                   "field_count": len(fields_def)},
        "tables": {"countries": {"columns": cols, "rows": table_rows}},
        "spans": [[0, 32, "header"], [32, hlen, "field_descriptors"],
                  [hlen, hlen + nrec*rlen, "records"]],
    }
