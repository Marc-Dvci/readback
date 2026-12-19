import struct, re

def read(data: bytes) -> dict:
    fnpts = struct.unpack_from("<i", data, 4)[0]
    ffirst = struct.unpack_from("<d", data, 8)[0]
    flast = struct.unpack_from("<d", data, 16)[0]
    title = data[0x58:0x58+80].split(b"\0")[0].decode("latin-1")
    ylabel = data[0xdb:0xdb+20].split(b"\0")[0].decode("latin-1")

    data_off = 0x220
    ys = struct.unpack_from("<%di" % fnpts, data, data_off)
    scale = 1.0 / (2 ** 23)

    step = (flast - ffirst) / (fnpts - 1) if fnpts > 1 else 0.0
    rows = []
    for i in range(fnpts):
        x = ffirst + step * i
        rows.append([x, ys[i] * scale])

    fields = {
        "fnpts": fnpts,
        "ffirst": ffirst,
        "flast": flast,
        "title": title,
        "ylabel": ylabel,
    }
    tail = data[0x3b00:].decode("latin-1", "replace")
    for m in re.finditer(r"([A-Z]+)=\s*([^\s]+(?:\s+[^\s]+)*?)(?=\s{2,}[A-Z]+=|$)", tail):
        fields[m.group(1)] = m.group(2).strip()

    return {
        "fields": fields,
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "intensity"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x220, "subheader"], [0x220, 0x220 + 4*fnpts, "samples"], [0x3b00, len(data), "params"]],
    }
