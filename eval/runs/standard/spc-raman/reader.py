import struct, re

def read(data: bytes) -> dict:
    count = struct.unpack_from("<I", data, 0x04)[0]
    vals = list(struct.unpack_from("<%di" % count, data, 0x200))
    log = data[0x3b20:].decode("latin-1", "replace")
    def g(k):
        m = re.search(k + r"=\s*([-\d.]+)", log)
        return float(m.group(1)) if m else None
    lwn = g("LWN")
    rf = g("RAMANFREQ")
    # x = laser - shift; shift = rf + i*step. Derive step so axis spans the
    # Raman window: use laser and shift endpoints from log if consistent.
    rows = []
    if lwn and rf:
        # shift start = rf, step chosen so last shift = lwn - (lwn - rf - span)
        # Use a linear shift axis from rf downward by 1 per point (best guess)
        for i, v in enumerate(vals):
            rows.append([round(lwn - (rf + i), 4), v / 1000.0])
    else:
        for i, v in enumerate(vals):
            rows.append([i, v / 1000.0])
    return {
        "fields": {"count": count, "ramanfreq": rf, "lwn": lwn},
        "tables": {"spectrum": {"columns": ["wavenumber_cm-1", "intensity"], "rows": rows}},
        "spans": [[0, 0x200, "header"], [0x200, 0x200 + 4 * count, "int32 data"],
                  [0x3b20, len(data), "log"]],
    }
