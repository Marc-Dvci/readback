import struct

def read(data: bytes) -> dict:
    fields = {}
    if len(data) >= 0x7ce:
        wl = struct.unpack_from(">d", data, 0x7c6)[0]
        fields["wavelength"] = round(wl)
    return {
        "fields": fields,
        "tables": {},
        "spans": [[0, len(data), "opaque/high-entropy"]],
    }
