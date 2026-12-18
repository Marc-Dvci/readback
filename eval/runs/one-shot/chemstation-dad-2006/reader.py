import struct

def _lzw_decompress(buf, nbytes):
    out = bytearray()
    i = 0
    n = len(buf)
    while i < n and len(out) < nbytes:
        ctrl = buf[i]; i += 1
        if ctrl == 0x01:  # literal run
            if i >= n: break
            cnt = buf[i]; i += 1
            out += buf[i:i+cnt]; i += cnt
        elif ctrl == 0x02:  # LZW
            if i >= n: break
            cnt = buf[i]; i += 1
            chunk = buf[i:i+cnt]; i += cnt
            out += _lzw_chunk(chunk)
        else:
            break
    return bytes(out)

def _lzw_chunk(chunk):
    # ChemStation LZW: 12-bit codes, little-endian bit packing
    out = bytearray()
    table = [bytes([k]) for k in range(256)]
    bits = 0; nbits = 0; pos = 0
    prev = None
    while True:
        while nbits < 12 and pos < len(chunk):
            bits |= chunk[pos] << nbits; nbits += 8; pos += 1
        if nbits < 12: break
        code = bits & 0xFFF; bits >>= 12; nbits -= 12
        if code == 0x100:  # clear
            table = [bytes([k]) for k in range(256)]
            prev = None; continue
        if code == 0x101:  # end
            break
        if code < len(table):
            entry = table[code]
        elif prev is not None:
            entry = prev + prev[:1]
        else:
            break
        out += entry
        if prev is not None and len(table) < 4096:
            table.append(prev + entry[:1])
        prev = entry
    return bytes(out)

def _cstr(data, off, maxlen=64):
    end = data.find(b"\x00", off, off + maxlen)
    if end < 0: end = off + maxlen
    return data[off:end].decode("latin-1", "replace")

def read(data: bytes) -> dict:
    fields = {}
    fields["file_type"] = _cstr(data, 0x05, 32)
    fields["sample"] = _cstr(data, 0x95, 32)
    fields["date"] = _cstr(data, 0xb3, 32)
    fields["instrument"] = _cstr(data, 0xd1, 16)
    fields["method"] = _cstr(data, 0xe5, 32)
    fields["software"] = _cstr(data, 0x143, 32)
    fields["version"] = _cstr(data, 0x164, 16)
    fields["signal_desc"] = _cstr(data, 0x255, 64)
    # wavelength from signal description "Sig=254,10"
    import re
    m = re.search(r"Sig=(\d+)", fields["signal_desc"])
    if m: fields["wavelength"] = int(m.group(1))
    # header numeric fields
    fields["n_points"] = struct.unpack_from("<I", data, 0x101)[0]
    fields["y_scale_raw"] = struct.unpack_from("<i", data, 0x118)[0]
    fields["y_scale_raw2"] = struct.unpack_from("<i", data, 0x11c)[0]
    fields["y_scale_raw3"] = struct.unpack_from("<i", data, 0x120)[0]
    fields["y_scale_raw4"] = struct.unpack_from("<i", data, 0x124)[0]
    fields["y_scale_raw5"] = struct.unpack_from("<i", data, 0x128)[0]
    fields["y_scale_raw6"] = struct.unpack_from("<i", data, 0x12c)[0]

    # decompress data block starting at 0x400
    raw = _lzw_decompress(data[0x400:], 0xfc0 - 0x400)
    fields["decompressed_len"] = len(raw)

    # interpret as int32 LE values
    n = len(raw) // 4
    vals = struct.unpack_from("<%di" % n, raw, 0) if n else ()
    # scale: try to derive from header; fallback 1.0
    scale = 1.0
    if fields["y_scale_raw3"]:
        scale = 1.0 / abs(fields["y_scale_raw3"]) if abs(fields["y_scale_raw3"]) > 1 else 1.0
    # time axis: assume evenly spaced, total minutes unknown -> use index
    rows = []
    for i, v in enumerate(vals):
        rows.append([float(i), float(v) * scale])
    return {
        "fields": fields,
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": rows}},
        "spans": [[0, 0x400, "header"], [0x400, len(data), "compressed data"]],
    }
