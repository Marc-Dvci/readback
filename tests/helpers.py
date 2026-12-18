"""Readers and model answers shared by the tests. The FID reader is the decode of the 2019 ChemStation case."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FID = ROOT / "cases" / "files" / "chemstation-fid-2019" / "yellow.D_FID1A.ch"
FID_SIBLING = ROOT / "cases" / "files" / "chemstation-fid-2019" / "sibling" / "pink.D_DAD1A.ch"
NOISE = ROOT / "cases" / "files" / "control-noise" / "control_noise.bin"

FID_READER = """import struct


def text(data, off):
    n = data[off]
    return data[off + 1 : off + 1 + 2 * n].decode("utf-16-le")


def read(data):
    n = (len(data) - 0x1800) // 8
    vals = struct.unpack_from("<%dd" % n, data, 0x1800)
    t0, t1 = struct.unpack_from(">ff", data, 0x116 + 4)
    scale = struct.unpack_from(">d", data, 0x127C)[0]
    step = (t1 - t0) / (n - 1)
    rows = [[(t0 + i * step) / 60000.0, v * scale] for i, v in enumerate(vals)]
    return {
        "fields": {"method": text(data, 0xA0E), "instrument": text(data, 0xC11)},
        "tables": {"signal": {"columns": ["time_min", "pA"], "rows": rows}},
        "spans": [[0, 0x1800, "header"], [0x1800, len(data), "samples"]],
    }
"""

RAW_READER = """import struct


def read(data):
    n = (len(data) - 0x1800) // 8
    vals = struct.unpack_from("<%dd" % n, data, 0x1800)
    return {"tables": {"signal": {"columns": ["i", "v"], "rows": [[i, v] for i, v in enumerate(vals)]}}}
"""


def fenced(code: str, before: str = "Here is a reader.") -> str:
    return f"{before}\n```python\n{code}```\n"


PROBE = 'Let me look at the header.\n```probe\n{"hexdump": [[278, 16]], "find_text": ["Mustang"]}\n```'
