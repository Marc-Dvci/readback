"""Delta-coded samples and the axis and scale a header stores: the two solvers that need no model."""

import math
import os
import struct

import numpy as np

from app import axis, bytescan
from app.checks import Check
from app.output import Column, ReaderOutput, Table


def _signal(n: int) -> list[int]:
    return [int(2000 * math.exp(-(((i - n / 2) / 40) ** 2)) + 50 * math.sin(i / 9)) + 100_000 for i in range(n)]


def _delta_file(values: list[int], order: str = ">", segment: int = 30, tag: int = 0x10) -> bytes:
    """A header (time range in ms at 0x11a, scale at 0x284), then [tag, count] segments of 16-bit steps."""
    head = bytearray(0x400)
    struct.pack_into(">ii", head, 0x11A, 1500, 1500 + 400 * (len(values) - 1))
    struct.pack_into(">d", head, 0x284, 0.00048828125)
    body = bytearray()
    prev = 0
    for k in range(0, len(values), segment):
        chunk = values[k : k + segment]
        body += bytes([tag, len(chunk)])
        for v in chunk:
            step = v - prev
            if -32767 <= step <= 32767:
                body += struct.pack(order + "h", step)
            else:
                body += struct.pack(order + "h", -32768) + struct.pack(order + "i", v)
            prev = v
    return bytes(head) + bytes(body) + b"\x00" * 64


def test_delta_layouts_find_segmented_steps_and_decode_them() -> None:
    vals = _signal(900)
    data = _delta_file(vals)
    found = bytescan.delta_layouts(data, 0x400, len(data))
    assert found, "a segmented delta stream is found"
    lay = found[0]
    assert (lay.offset, lay.order, lay.tag, lay.values) == (0x400, ">", 0x10, 900)
    assert lay.escapes == 1  # the first value is stored whole
    assert lay.first[:3] == tuple(float(v) for v in vals[:3])
    assert "delta-coded from 0x400" in lay.describe()


def test_delta_layouts_find_little_endian_streams_too() -> None:
    data = _delta_file(_signal(600), order="<")
    found = bytescan.delta_layouts(data, 0x400, len(data))
    assert found and found[0].order == "<"


def test_delta_layouts_ignore_random_bytes_and_plain_samples() -> None:
    noise = os.urandom(8192)
    assert bytescan.delta_layouts(noise, 0, len(noise)) == []
    # Plain big-endian int16 samples whose high byte never changes must not pass for [tag, count] segments.
    plain = b"".join(struct.pack(">h", -1000 + (i % 7)) for i in range(2000))
    assert bytescan.delta_layouts(plain, 0, len(plain)) == []


def _output(values: list[float], axis_values: list[float]) -> ReaderOutput:
    cols = [
        Column("time_min", True, num=np.array(axis_values, dtype=float)),
        Column("value", True, num=np.array(values, dtype=float)),
    ]
    return ReaderOutput(tables=[Table("signal", cols)])


def test_axis_search_finds_the_stored_time_range_and_scale() -> None:
    vals = _signal(900)
    data = _delta_file(vals)
    scale = 0.00048828125
    rows = [100, 450, 700]
    checks = [
        Check("point", x=f"{(1500 + 400 * r) / 60000:.3f}", y=f"{vals[r] * scale:.3f}", note="cursor") for r in rows
    ]
    out = _output([float(v) for v in vals], [i * 0.001 for i in range(len(vals))])  # right values, wrong axis
    fits = axis.search(data, out, checks)
    assert fits, "the stored start/end pair and scale are found"
    fit, n = fits[0]
    assert (fit.kind, fit.offset, fit.unit, fit.how, n) == ("i4be", 0x11A, " / 60000", "start and end", 900)
    assert math.isclose(fit.scale, scale, rel_tol=1e-4)
    text = axis.note(data, out, checks)
    assert "0x11a" in text and "f8be at 0x284" in text


def test_axis_search_stays_quiet_when_the_points_fit_no_stored_pair() -> None:
    vals = _signal(900)
    data = _delta_file(vals)
    checks = [Check("point", x="3.333", y="1.234"), Check("point", x="7.777", y="9.876")]
    out = _output([float(v) for v in vals], [i * 0.001 for i in range(len(vals))])
    assert axis.search(data, out, checks) == []
    assert axis.note(data, out, checks) == ""


def test_series_start_follows_a_float_stream_back_across_quiet_regions() -> None:
    quiet = [1000.0 + (i % 3) for i in range(2000)]
    peak = [1000.0 + 5e5 * math.exp(-(((i - 300) / 30) ** 2)) for i in range(1000)]
    data = b"\x00" * 0x800 + np.array(quiet + peak, dtype="<f8").tobytes()
    late = bytescan.TypeGuess("f8le", 0x800 + 2000 * 8, 8, 0.01, ())
    assert bytescan.series_start(data, late) == 0x800
    # Integer series are left where they were found.
    assert bytescan.series_start(data, bytescan.TypeGuess("i2le", 0x900, 2, 0.01, ())) == 0x900
