import struct

def read(data: bytes) -> dict:
    fields = {}
    fields["wavelength"] = round(struct.unpack_from(">d", data, 0x7c6)[0])
    return {"fields": fields, "tables": {}, "spans": [[0x7c6, 0x7ce, "wavelength"]]}
