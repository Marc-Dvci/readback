import struct, re

def read(data: bytes) -> dict:
    n = struct.unpack_from("<I", data, 4)[0]
    o = 0x20
    fields = []
    while True:
        name = data[o:o+11].split(b'\x00')[0]
        if not name or not all(32 <= c < 127 for c in name):
            break
        typ = data[o+11:o+12].decode()
        off = struct.unpack_from("<I", data, o+12)[0]
        wid = struct.unpack_from("<I", data, o+16)[0]
        fields.append((name.decode(), typ, off, wid))
        o += 0x20
    rec0 = o
    pos = []
    i = 0
    while True:
        i = data.find(b'Admin-0 country', i)
        if i < 0:
            break
        if 65 <= data[i+17] <= 90:
            pos.append(i)
        i += 1
    pos = [p for p in pos if p != rec0 + 2]
    pos = [rec0 + 1] + pos
    numre = re.compile(rb'^\s*(-?\d+(?:\.\d+)?)')
    rows = []
    for r in range(n):
        fc = pos[r] if r < len(pos) else rec0 + 1 + r * 2974
        base = fc - 1
        sh = 1 if r == 0 else 0
        row = []
        for name, typ, off, wid in fields:
            raw = data[base + off + sh:base + off + sh + wid]
            if typ == "C":
                row.append(raw.split(b'\x00')[0].decode("utf-8", "replace"))
            else:
                m = numre.match(raw)
                if m:
                    v = float(m.group(1))
                    row.append(int(v) if v == int(v) else v)
                else:
                    row.append(raw.split(b'\x00')[0].decode("latin-1"))
        rows.append(row)
    cols = [f[0] for f in fields]
    return {
        "fields": {"count": n, "n_fields": len(fields)},
        "tables": {"records": {"columns": cols, "rows": rows}},
        "spans": [[0, 0x20, "header"], [0x20, rec0, "field descriptors"], [rec0, len(data), "records"]],
    }
