import struct

def read(data: bytes) -> dict:
    nrec = struct.unpack_from("<I", data, 4)[0]
    hlen = struct.unpack_from("<H", data, 8)[0]
    rlen = struct.unpack_from("<H", data, 10)[0]
    off = 32
    fields = []
    while off < len(data) and data[off] != 0x0D:
        name = data[off:off+11].split(b'\x00')[0].decode('latin1')
        typ = chr(data[off+11])
        flen = data[off+16]
        fdec = data[off+17]
        fields.append((name, typ, flen, fdec))
        off += 32
    # field positions within a record (byte 0 is deletion flag)
    pos = 1
    fmap = {}
    for name, typ, flen, fdec in fields:
        fmap[name] = (pos, flen, fdec, typ)
        pos += flen

    def get(rec, name):
        p, l, d, t = fmap[name]
        raw = rec[p:p+l]
        if t == 'C':
            return raw.decode('latin1').rstrip('\x00 ').strip()
        s = raw.decode('latin1').strip()
        if not s:
            return None
        try:
            return float(s) if d else int(s)
        except ValueError:
            return s

    cols = [f[0] for f in fields]
    rows = []
    for i in range(nrec):
        start = hlen + i * rlen
        rec = data[start:start+rlen]
        if not rec or rec[0:1] == b'*':
            continue
        rows.append([get(rec, c) for c in cols])

    return {
        "fields": {
            "record_count": nrec,
            "header_length": hlen,
            "record_length": rlen,
            "field_count": len(fields),
        },
        "tables": {"records": {"columns": cols, "rows": rows}},
        "spans": [[0, hlen, "header"], [hlen, hlen + nrec*rlen, "records"]],
    }
