import struct, statistics

def read(data: bytes) -> dict:
    N = len(data) * 2 // 3
    vals = []
    i = 0
    while len(vals) < N and i + 2 < len(data):
        vals.append(data[i] | ((data[i+1] & 0x0f) << 8))
        vals.append(data[i+2] | ((data[i+1] & 0xf0) << 4))
        i += 3
    ch0 = vals[0::2]
    n = len(ch0)
    dur = len(data) / 3250.0
    rate = (n - 1) / dur
    mn, mx = min(ch0), max(ch0)
    med = statistics.median(ch0)
    gain = (mx - mn) / 86.5
    baseline = med - (mx - mn) / 159.3
    rows = []
    for k, r in enumerate(ch0):
        rows.append([k / rate, (r - baseline) / gain])
    return {
        "fields": {"lead": "MLII", "rate_hz": rate, "n_samples": n,
                   "baseline": baseline, "gain": gain},
        "tables": {"signal": {"columns": ["time_s", "value_mV"], "rows": rows}},
        "spans": [[0, len(data), "WFDB 212 interleaved 2ch"]],
    }
