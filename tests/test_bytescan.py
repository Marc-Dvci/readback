"""The byte views the agent asks for: hex dumps, embedded text, and where a known value is stored."""

import struct

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app import bytescan


def test_hexdump_shows_offset_hex_and_printable_text() -> None:
    line = bytescan.hexdump(b"ABC\x00\xff", 0, 16)
    assert line.startswith("00000000  41 42 43 00 ff")
    assert line.endswith("|ABC..|")


def test_hexdump_aligns_a_dump_that_starts_mid_row() -> None:
    data = bytes(range(32))
    first = bytescan.hexdump(data, 18, 4).splitlines()[0]
    assert first.startswith("00000010  ")
    assert "12 13 14 15" in first


def test_hexdump_clamps_offsets_past_the_end() -> None:
    assert bytescan.hexdump(b"abc", 10, 16) == ""


def test_strings_finds_ascii_and_utf16_text_with_offsets() -> None:
    data = b"\x00\x01HELLO\x01\x01" + "Method".encode("utf-16le") + b"\x00\x00"
    found = {(h.encoding, h.value): h.offset for h in bytescan.strings(data)}
    assert found[("ascii", "HELLO")] == 2
    assert found[("utf16le", "Method")] == 9


def test_strings_ignores_runs_shorter_than_four_characters() -> None:
    assert bytescan.strings(b"\x00ab\x00cd\x00") == []


@pytest.mark.parametrize(
    ("fmt", "encoding"),
    [
        ("<h", "int16le"),
        (">h", "int16be"),
        ("<i", "int32le"),
        (">i", "int32be"),
        ("<f", "float32le"),
        (">f", "float32be"),
        ("<d", "float64le"),
        (">d", "float64be"),
    ],
)
def test_locate_number_finds_each_encoding(fmt: str, encoding: str) -> None:
    value = 1234 if fmt[-1] in "hi" else 1234.5
    data = b"\x07" * 13 + struct.pack(fmt, value) + b"\x07" * 9
    hits = bytescan.locate_number(data, value, 1e-3)
    assert any(h.offset == 13 and h.encoding == encoding for h in hits)


def test_locate_number_skips_integer_encodings_for_fractions() -> None:
    data = struct.pack("<i", 12) + struct.pack("<d", 12.5)
    assert all(h.encoding.startswith("float") for h in bytescan.locate_number(data, 12.5, 1e-6))


def test_locate_number_respects_the_tolerance() -> None:
    data = struct.pack("<d", 820.3834)
    assert bytescan.locate_number(data, 820.383, 0.0005)
    assert not bytescan.locate_number(data, 820.383, 0.0001)


@given(st.floats(min_value=-1e9, max_value=1e9, allow_nan=False), st.integers(min_value=0, max_value=40))
def test_a_stored_float64_is_always_found(value: float, offset: int) -> None:
    data = bytes(offset) + struct.pack("<d", value) + bytes(5)
    hits = bytescan.locate_number(data, value, 1e-9 * max(1.0, abs(value)), limit_per_type=64)
    assert any(h.offset == offset and h.encoding == "float64le" for h in hits)


def test_locate_text_matches_ascii_ignoring_case_and_utf16() -> None:
    data = b"xxdd-alk6b.mxx" + "DD-ALK6B.M".encode("utf-16le")
    hits = bytescan.locate_text(data, "DD-ALK6B.M")
    assert {(h.offset, h.encoding) for h in hits} == {(2, "ascii"), (14, "utf16le")}


def test_locate_text_of_nothing_finds_nothing() -> None:
    assert bytescan.locate_text(b"abc", "") == []


def test_regions_label_zero_padding_text_and_noise() -> None:
    import random

    rnd = random.Random(1)
    data = bytes(256) + b"A" * 256 + bytes(rnd.randrange(256) for _ in range(512))
    labels = [r[2] for r in bytescan.regions(data)]
    assert labels == ["zeros", "text", "high-entropy"]


def test_entropy_of_one_repeated_byte_is_zero() -> None:
    assert bytescan.entropy_profile(b"\x05" * 300) == [0.0, 0.0]


def test_summary_names_the_size_and_the_text_found() -> None:
    text = bytescan.summary(b"HEADER v1\x00" + bytes(40), "x.bin")
    assert "Size: 50 bytes" in text
    assert "'HEADER v1'" in text


@pytest.mark.parametrize(("raw", "expected"), [(16, 16), ("0x1a", 26), ("42", 42), (7.9, 7)])
def test_parse_offset_accepts_ints_and_hex_strings(raw: object, expected: int) -> None:
    assert bytescan.parse_offset(raw) == expected


@pytest.mark.parametrize("raw", [True, None, "zz", float("nan")])
def test_parse_offset_refuses_what_is_not_an_offset(raw: object) -> None:
    with pytest.raises(ValueError):
        bytescan.parse_offset(raw)


def smooth(n: int = 600) -> list[float]:
    import math

    return [1000.0 + 300.0 * math.sin(i / 40.0) for i in range(n)]


def test_guess_types_finds_float64_and_not_its_top_half() -> None:
    data = bytes(64) + struct.pack(f"<{600}d", *smooth())
    best = bytescan.guess_types(data, 64, len(data))[0]
    assert (best.kind, best.offset, best.stride) == ("f8le", 64, 8)


def test_guess_types_finds_interleaved_int16_channels() -> None:
    vals = smooth()
    rows = [v for x in vals for v in (int(x), int(x) // 3 + 5, -int(x) // 4, int(x) // 2)]
    data = struct.pack(f"<{len(rows)}h", *rows)
    best = bytescan.guess_types(data, 0, len(data))[0]
    assert best.kind in ("i2le", "u2le") and best.stride == 8


def test_noise_has_no_plain_type() -> None:
    import random

    rnd = random.Random(7)
    data = bytes(rnd.randrange(256) for _ in range(8192))
    assert "no plain numeric type" in bytescan.describe_guesses(bytescan.guess_types(data, 0, len(data)))


def test_guess_types_finds_two_12_bit_values_packed_in_three_bytes() -> None:
    a = [int(500 + 300 * __import__("math").sin(i / 30)) for i in range(800)]
    b = [int(-200 + 150 * __import__("math").cos(i / 45)) for i in range(800)]
    out = bytearray()
    for x, y in zip(a, b, strict=True):
        x &= 0xFFF
        y &= 0xFFF
        out += bytes([x & 0xFF, ((x >> 8) & 0x0F) | ((y >> 4) & 0xF0), y & 0xFF])
    best = bytescan.guess_types(bytes(out), 0, len(out))[0]
    assert best.kind.startswith("packed12 (low byte") and best.stride == 3
