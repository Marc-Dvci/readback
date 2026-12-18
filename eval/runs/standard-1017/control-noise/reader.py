import struct

def read(data: bytes) -> dict:
    fields = {}
    spans = []
    # Wavelength field: float64be at 0x7c6 (verified: 253.63, displayed as 254)
    if len(data) >= 0x7ce:
        wl = struct.unpack_from(">d", data, 0x7c6)[0]
        fields["wavelength"] = round(wl)
        spans.append([0x7c6, 0x7ce, "wavelength_f8be"])
    # The remainder of the file is uniformly high-entropy (encrypted/compressed):
    # no plaintext text, date, or signal samples are recoverable from the bytes.
    fields["encoding"] = "encrypted_or_compressed"
    fields["size_bytes"] = len(data)
    spans.append([0, len(data), "encrypted_payload"])
    return {
        "fields": fields,
        "tables": {},
        "spans": spans,
    }
