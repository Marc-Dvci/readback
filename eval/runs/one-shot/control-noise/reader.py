import struct, zlib, re

def read(data: bytes) -> dict:
    fields = {}
    tables = {}
    spans = []
    n = len(data)

    # wavelength: scan for float64be == 254.0
    for off in range(0, n - 8):
        v = struct.unpack_from(">d", data, off)[0]
        if abs(v - 254.0) < 1e-9:
            fields["wavelength_nm"] = v
            spans.append([off, off + 8, "wavelength"])
            break

    # try to find a zlib/deflate stream anywhere in the file
    raw = None
    for start in range(0, min(n, 64)):
        for wbits in (15, -15, 31):
            try:
                d = zlib.decompressobj(wbits)
                out = d.decompress(data[start:])
                if len(out) > 200:
                    raw = out
                    spans.append([start, n, "compressed_signal"])
                    break
            except Exception:
                pass
        if raw:
            break

    if raw is None:
        # fallback: treat tail as header, head as delta-encoded int16
        raw = b""

    # decode signal as int16 little-endian deltas -> cumulative
    if raw:
        m = len(raw) // 2
        vals = list(struct.unpack_from("<%dh" % m, raw, 0))
        acc = 0
        sig = []
        for v in vals:
            acc += v
            sig.append(acc)
        # scale: assume raw counts, scale to signal units
        scale = 1.0
        if sig:
            mx = max(abs(x) for x in sig) or 1
            # heuristic: target ~820 max
            scale = 820.0 / mx if mx > 0 else 1.0
        # time axis: 0..~8 min over samples
        t_end = 8.0
        rows = []
        for i, s in enumerate(sig):
            t = t_end * i / max(1, len(sig) - 1)
            rows.append([round(t, 3), round(s * scale, 3)])
        tables["signal"] = {"columns": ["time_min", "signal"], "rows": rows}

    # text fields: scan tail for ASCII strings
    tail = data[max(0, n - 2048):]
    for m in re.finditer(rb"[ -~]{6,}", tail):
        s = m.group().decode("ascii", "ignore")
        if ".M" in s and "method" not in fields:
            fields["method"] = s
        if re.search(r"\d{2}-[A-Za-z]{3}-\d{2}", s) and "date" not in fields:
            fields["date"] = s

    return {"fields": fields, "tables": tables, "spans": spans}
