import struct

def read(data: bytes) -> dict:
    rate = struct.unpack_from(">h", data, 0x1bb)[0]
    nsweeps = struct.unpack_from("<i", data, 0x10)[0]
    adc_range = struct.unpack_from("<f", data, 0x86)[0]
    adc_res = struct.unpack_from("<i", data, 0x8a)[0]
    nch = 2
    data_start = 0x1800
    total = (len(data) - data_start) // 2
    per_ch = total // nch
    per_sweep = per_ch // nsweeps
    off0 = struct.unpack_from(">f", data, 0x3300)[0] * adc_range
    gain = struct.unpack_from("<f", data, 0x100)[0]
    scale = adc_range / (adc_res * gain) if gain else 1.0
    rows = []
    for sw in range(nsweeps):
        for i in range(per_sweep):
            idx = sw*per_sweep + i
            off = data_start + idx*4
            if off+4 > len(data): break
            c0 = struct.unpack_from("<h", data, off)[0]
            c1 = struct.unpack_from("<h", data, off+2)[0]
            t = i / rate
            rows.append([sw+1, t, c0*scale+off0, c1*scale+off0])
    return {
        "fields": {"sample_rate_hz": rate, "sweeps": nsweeps, "channels": nch,
                   "samples_per_sweep": per_sweep, "scale": scale, "offset": off0},
        "tables": {"signal": {"columns": ["sweep","time_s","ch0_pA","ch1_pA"], "rows": rows}},
        "spans": [[0,0x1800,"header"],[0x1800,len(data),"samples"]],
    }
