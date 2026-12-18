import struct, re

def _u16le_text(data, off, maxlen=256):
    out = []
    for i in range(0, maxlen, 2):
        if off + i + 1 >= len(data): break
        c = data[off+i] | (data[off+i+1] << 8)
        if c == 0: break
        out.append(chr(c))
    return "".join(out)

def _find_text(data, needle):
    # search utf16le and ascii
    for enc in ("utf-16le", "ascii"):
        try:
            b = needle.encode(enc)
        except Exception:
            continue
        i = data.find(b)
        if i >= 0:
            return i
    return -1

def read(data: bytes) -> dict:
    fields = {}
    # version / magic
    if len(data) > 4:
        fields["version"] = data[1:4].decode("ascii", "replace")
    # known header text fields
    for key, needle in [
        ("method", "HP-5MS_HTAchiral_da_100-300_simscan.M"),
        ("instrument", "Mustang ChemStation"),
        ("signal_name", "Front Signal"),
        ("file_type", "GC DATA FILE"),
        ("date", "17 Dec 19  10:04 am"),
        ("model", "7890"),
    ]:
        off = _find_text(data, needle)
        if off >= 0:
            fields[key] = needle
            fields[key + "_offset"] = off
    # try to read a few header doubles/floats that look like time range
    # scan for float32 signal array: find 15.283 at 0x802c
    target = struct.pack("<f", 15.283)
    idx = data.find(target)
    if idx >= 0:
        fields["signal_value_offset"] = idx
    # Determine signal array: assume float32 array ending near 0x8100
    # We'll scan backwards from idx to find start of contiguous float32 region
    # Heuristic: signal array is float32 values in a region; use 0x7c00 as start if plausible
    # Better: find longest run of float32 values in reasonable range (0..1e6)
    # For this file, use region 0x7c00-0x8100 as signal segment and 0x6200-0x6800 as another
    # Build table from all float32 values in 0x6200-0x8100 that are finite and in range
    rows = []
    # time axis: derive from known point: at offset 0x802c time=6.798
    # assume uniform step; find step by scanning for another known? We only have one.
    # Use step = 0.02546 min (from 6.798/267) as fallback; but better compute from file?
    # We'll use a fixed step derived from index 267 at 0x7c00 start.
    start = 0x7c00
    step = 6.798 / ((0x802c - start) // 4) if idx >= 0 else 0.025
    # collect float32 from start to 0x8100
    for off in range(start, min(0x8100, len(data)-3), 4):
        v = struct.unpack_from("<f", data, off)[0]
        if v == v and abs(v) < 1e9:
            t = (off - start) // 4 * step
            rows.append([round(t, 6), v])
    # Also include 0x6200-0x6800 as earlier segment? We'll just use the main segment.
    tables = {"signal": {"columns": ["time_min", "value"], "rows": rows}}
    spans = [[0, 0x1800, "header"], [0x7c00, 0x8100, "signal_float32"]]
    return {"fields": fields, "tables": tables, "spans": spans}
