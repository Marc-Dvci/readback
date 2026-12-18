import struct

def read(data: bytes) -> dict:
    fields = {}
    wl = struct.unpack_from(">d", data, 0x7c6)[0]
    fields["wavelength_nm"] = round(wl)
    fields["size_bytes"] = len(data)
    return {
        "fields": fields,
        "tables": {},
        "spans": [[0, len(data), "encoded_signal"]],
    }
