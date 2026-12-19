"""Deterministic views of a file's bytes: hex dumps, embedded text, where a known value is stored, and entropy.

The agent asks for these views; nothing here calls a model.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np

NUMERIC_TYPES: tuple[tuple[str, str], ...] = (
    ("int16le", "<i2"),
    ("int16be", ">i2"),
    ("uint16le", "<u2"),
    ("uint16be", ">u2"),
    ("int32le", "<i4"),
    ("int32be", ">i4"),
    ("uint32le", "<u4"),
    ("uint32be", ">u4"),
    ("float32le", "<f4"),
    ("float32be", ">f4"),
    ("float64le", "<f8"),
    ("float64be", ">f8"),
)


@dataclass(frozen=True)
class Hit:
    offset: int
    encoding: str
    value: float | str


def hexdump(data: bytes, offset: int = 0, length: int = 256, width: int = 16) -> str:
    """Classic hex dump: offset, hex bytes, printable ASCII."""
    if offset >= len(data) or length <= 0:
        return ""
    offset = max(0, offset)
    end = min(len(data), offset + length)
    lines = []
    for row in range(offset - offset % width, end, width):
        chunk = data[max(row, offset) : min(row + width, end)]
        pad = max(row, offset) - row
        hexpart = "   " * pad + " ".join(f"{b:02x}" for b in chunk)
        text = " " * pad + "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{row:08x}  {hexpart:<{width * 3 - 1}}  |{text}|")
    return "\n".join(lines)


_ASCII_RUN = re.compile(rb"[\x20-\x7e]{4,}")
_UTF16_RUN = re.compile(rb"(?:[\x20-\x7e]\x00){4,}")


def strings(data: bytes, min_len: int = 4, limit: int = 200) -> list[Hit]:
    """Printable runs in ASCII and in UTF-16LE, in file order."""
    found: list[Hit] = []
    for m in _ASCII_RUN.finditer(data):
        if len(m.group()) >= min_len:
            found.append(Hit(m.start(), "ascii", m.group().decode("ascii")))
    for m in _UTF16_RUN.finditer(data):
        text = m.group().decode("utf-16le")
        if len(text) >= min_len:
            found.append(Hit(m.start(), "utf16le", text))
    found.sort(key=lambda h: (h.offset, h.encoding))
    return found[:limit]


def locate_text(data: bytes, text: str, limit: int = 8) -> list[Hit]:
    """Where a text is stored: ASCII or Latin-1, UTF-16LE and UTF-16BE, ignoring case."""
    hits: list[Hit] = []
    if not text:
        return hits
    for enc in ("latin-1", "utf-16le", "utf-16be"):
        try:
            needle = text.encode(enc)
        except UnicodeEncodeError:
            continue
        pattern = re.compile(re.escape(needle), re.IGNORECASE) if enc == "latin-1" else re.compile(re.escape(needle))
        for m in pattern.finditer(data):
            hits.append(Hit(m.start(), {"latin-1": "ascii", "utf-16le": "utf16le", "utf-16be": "utf16be"}[enc], text))
            if len(hits) >= limit:
                return hits
    return hits


def locate_number(data: bytes, value: float, tol: float, limit_per_type: int = 6) -> list[Hit]:
    """Where a number is stored, trying 16, 32 and 64-bit integers and floats in both byte orders.

    Integers are tried only when the value is a whole number. Floats match within `tol`.
    """
    hits: list[Hit] = []
    buf = np.frombuffer(data, dtype=np.uint8)
    whole = abs(value - round(value)) <= 1e-12 and abs(value) < 2**63
    for name, dtype in NUMERIC_TYPES:
        dt = np.dtype(dtype)
        is_float = dt.kind == "f"
        if not is_float and not whole:
            continue
        if not is_float:
            info = np.iinfo(dt)
            if not info.min <= round(value) <= info.max:
                continue
        found = 0
        for align in range(dt.itemsize):
            n = (len(buf) - align) // dt.itemsize
            if n <= 0:
                continue
            arr = buf[align : align + n * dt.itemsize].view(dt)
            if is_float:
                with np.errstate(invalid="ignore", over="ignore"):
                    mask = np.abs(arr.astype(np.float64) - value) <= tol
                mask &= np.isfinite(arr)
            else:
                mask = arr == round(value)
            for idx in np.flatnonzero(mask)[: limit_per_type - found]:
                off = align + int(idx) * dt.itemsize
                hits.append(Hit(off, name, float(arr[idx])))
                found += 1
            if found >= limit_per_type:
                break
    hits.sort(key=lambda h: h.offset)
    return hits


def entropy_profile(data: bytes, block: int = 256) -> list[float]:
    """Shannon entropy (bits per byte) of each block."""
    out = []
    for start in range(0, len(data), block):
        chunk = data[start : start + block]
        counts = np.bincount(np.frombuffer(chunk, dtype=np.uint8), minlength=256)
        p = counts[counts > 0] / len(chunk)
        out.append(float(-(p * np.log2(p)).sum()))
    return out


def regions(data: bytes, block: int = 256) -> list[tuple[int, int, str]]:
    """Group blocks into runs of similar content: zero padding, text, low entropy, high entropy."""
    if not data:
        return []
    labels = []
    for start, h in zip(range(0, len(data), block), entropy_profile(data, block), strict=True):
        chunk = data[start : start + block]
        printable = sum(1 for b in chunk if 32 <= b < 127) / len(chunk)
        if not any(chunk):
            labels.append("zeros")
        elif printable > 0.85:
            labels.append("text")
        elif h < 4.0:
            labels.append("low-entropy")
        else:
            labels.append("high-entropy")
    out: list[tuple[int, int, str]] = []
    for i, label in enumerate(labels):
        start = i * block
        end = min(len(data), start + block)
        if out and out[-1][2] == label:
            out[-1] = (out[-1][0], end, label)
        else:
            out.append((start, end, label))
    return out


def magic(data: bytes) -> str:
    head = data[:16]
    return " ".join(f"{b:02x}" for b in head) + f"  |{''.join(chr(b) if 32 <= b < 127 else '.' for b in head)}|"


def summary(data: bytes, name: str, head: int = 512, max_strings: int = 40) -> str:
    """The first view the agent gets of a file."""
    parts = [f"File: {name}", f"Size: {len(data)} bytes (0x{len(data):x})", f"First bytes: {magic(data)}", ""]
    parts.append(f"Hex dump of the first {min(head, len(data))} bytes:")
    parts.append(hexdump(data, 0, head))
    parts.append("")
    parts.append("Regions (256-byte blocks):")
    for start, end, label in regions(data)[:40]:
        parts.append(f"  0x{start:06x}-0x{end:06x}  {label}  ({end - start} bytes)")
    found = strings(data, limit=max_strings)
    if found:
        parts.append("")
        parts.append("Text found in the file (offset, encoding, text):")
        for h in found:
            text = str(h.value)
            parts.append(f"  0x{h.offset:06x}  {h.encoding:8s} {text[:80]!r}")
    return "\n".join(parts)


def parse_offset(value: object) -> int:
    """Offsets from the agent may be ints or strings like '0x1a0'."""
    if isinstance(value, bool):
        raise ValueError("offset must be a number")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return int(value)
    if isinstance(value, str):
        return int(value.strip(), 0)
    raise ValueError(f"not an offset: {value!r}")


GUESS_TYPES: tuple[tuple[str, str], ...] = (
    ("f8le", "<f8"),
    ("f8be", ">f8"),
    ("f4le", "<f4"),
    ("f4be", ">f4"),
    ("i4le", "<i4"),
    ("i4be", ">i4"),
    ("i2le", "<i2"),
    ("i2be", ">i2"),
    ("u2le", "<u2"),
    ("u2be", ">u2"),
)


@dataclass(frozen=True)
class TypeGuess:
    kind: str
    offset: int
    stride: int
    roughness: float
    first: tuple[float, ...]


def guess_types(data: bytes, start: int, end: int, max_values: int = 4096, top: int = 4) -> list[TypeGuess]:
    """Rank plain sample types for a region by how smooth the series they give is.

    Recorded signals change little from one sample to the next, so the right type, alignment and record size give a
    smooth series; a wrong one (for example the top half of a float64 read as a float32) gives jumps or noise.
    Roughness is one minus the lag-1 autocorrelation: near 0 is smooth, near 1 is noise. Series that are mostly zero
    or take few distinct values (padding, flags) are skipped.
    """
    buf = np.frombuffer(data[start:end], dtype=np.uint8)
    guesses: list[TypeGuess] = []
    for kind, code in GUESS_TYPES:
        dt = np.dtype(code)
        strides = (1, 2) if dt.itemsize == 8 else (1, 2, 3, 4)
        for stride in (dt.itemsize * k for k in strides):
            for align in range(0, stride, dt.itemsize if stride > dt.itemsize else 1):
                usable = len(buf) - align
                n = min(max_values, usable // stride)
                if n < 16:
                    continue
                rows = buf[align : align + n * stride].reshape(n, stride)[:, : dt.itemsize]
                with np.errstate(invalid="ignore", over="ignore"):
                    vals = np.ascontiguousarray(rows).view(dt).ravel().astype(np.float64)
                if not np.isfinite(vals).all() or np.abs(vals).max() > 1e15:
                    continue
                if dt.kind == "f" and np.count_nonzero((np.abs(vals) < 1e-30) & (vals != 0)):
                    continue
                if np.mean(vals == 0) > 0.5 or len(np.unique(vals)) < max(8, n // 50):
                    continue
                centred = vals - vals.mean()
                denom = float(np.dot(centred, centred))
                if denom <= 0:
                    continue
                rough = 1.0 - float(np.dot(centred[:-1], centred[1:]) / denom)
                if dt.itemsize >= 4 and _halves_smooth(rows, dt):
                    rough += 0.5  # two smooth halves: two narrower channels side by side, not one wide value
                guesses.append(TypeGuess(kind, start + align, stride, rough, tuple(float(v) for v in vals[:6])))
    guesses.extend(_packed12_guesses(buf, start, max_values))
    # A type that uses every byte beats a strided one that reads part of each record at the same smoothness: the
    # top half of a float64 read as a float32 is as smooth as the float64 itself.
    guesses.sort(
        key=lambda g: (
            round(g.roughness, 2),
            -(1.0 if g.kind.startswith("packed12") else int(g.kind[1]) / g.stride),
            g.stride,
        )
    )
    return guesses[:top]


def _roughness(vals: np.ndarray) -> float:
    centred = vals - vals.mean()
    denom = float(np.dot(centred, centred))
    if denom <= 0 or len(np.unique(vals)) < 8:
        return 1.0
    return 1.0 - float(np.dot(centred[:-1], centred[1:]) / denom)


def _halves_smooth(rows: np.ndarray, dt: np.dtype) -> bool:
    """Read each half of a wide value as a signed integer of half the width: both smooth means two channels."""
    half = dt.itemsize // 2
    order = ">" if dt.byteorder == ">" else "<"
    ht = np.dtype(f"{order}i{half}")
    first = np.ascontiguousarray(rows[:, :half]).view(ht).ravel().astype(np.float64)
    second = np.ascontiguousarray(rows[:, half : dt.itemsize]).view(ht).ravel().astype(np.float64)
    return _roughness(first) < 0.2 and _roughness(second) < 0.2


def describe_guesses(guesses: list[TypeGuess]) -> str:
    lines = []
    for g in guesses:
        if g.kind.startswith("packed12"):
            first = ", ".join(f"{v:.6g}" for v in g.first)
            lines.append(
                f"  {g.kind} from 0x{g.offset:x}, two values in every 3 bytes: roughness {g.roughness:.3f}; "
                f"first values {first}"
            )
            continue
        rec = "" if g.stride == int(g.kind[1]) else f", one value every {g.stride} bytes"
        first = ", ".join(f"{v:.6g}" for v in g.first)
        lines.append(f"  {g.kind} from 0x{g.offset:x}{rec}: roughness {g.roughness:.3f}; first values {first}")
    if not guesses or guesses[0].roughness > 0.5:
        return "  no plain numeric type gives a smooth series here: the samples are packed, delta-encoded or compressed"
    return "\n".join(lines)


HEADER_TYPES: tuple[tuple[str, str], ...] = (
    ("f8le", "<f8"),
    ("f8be", ">f8"),
    ("f4le", "<f4"),
    ("f4be", ">f4"),
    ("i4le", "<i4"),
    ("i4be", ">i4"),
    ("i2le", "<i2"),
    ("i2be", ">i2"),
)
CONSTANTS: tuple[tuple[str, float], ...] = (
    ("10", 10.0),
    ("100", 100.0),
    ("1000", 1000.0),
    ("1e6", 1e6),
    ("60", 60.0),
    ("3600", 3600.0),
    ("60000", 60000.0),
    ("2^15", 32768.0),
    ("2^16", 65536.0),
    ("2^31", 2147483648.0),
)


def header_numbers(data: bytes, end: int = 0x4000, step: int = 2) -> list[tuple[float, str]]:
    """Plausible numbers stored in the first `end` bytes, with where and how each is stored."""
    out: dict[float, str] = {}
    blob = data[: min(len(data), end)]
    for kind, code in HEADER_TYPES:
        dt = np.dtype(code)
        for off in range(0, len(blob) - dt.itemsize + 1, step):
            with np.errstate(all="ignore"):
                v = float(np.frombuffer(blob, dtype=dt, count=1, offset=off)[0])
            if not np.isfinite(v) or v == 0 or abs(v) < 1e-9 or abs(v) > 1e9:
                continue
            if dt.kind == "f" and abs(v) < 1e-6:
                continue
            if dt.kind == "i" and abs(v) < 2:
                continue
            out.setdefault(v, f"{v:.8g} ({kind} at 0x{off:x})")
    return sorted(((v, d) for v, d in out.items()), key=lambda t: t[0])


def explain_number(data: bytes, target: float, rel: float = 2e-6, limit: int = 4) -> list[str]:
    """Which stored numbers make `target`: one number, its inverse, or a product or quotient of two
    (or of one and a usual constant). Plain arithmetic over the file's first bytes; no model."""
    if not np.isfinite(target) or target == 0:
        return []
    nums = header_numbers(data)
    if not nums:
        return []
    vals = np.array([v for v, _ in nums])
    desc = [d for _, d in nums]
    found: list[str] = []

    def close(x: np.ndarray) -> np.ndarray:
        with np.errstate(all="ignore"):
            return np.abs(x / target - 1) <= rel

    for i in np.flatnonzero(close(vals))[:limit]:
        found.append(f"{target:.8g} is stored as {desc[i]}")
    for i in np.flatnonzero(close(1.0 / vals))[:limit]:
        found.append(f"{target:.8g} = 1 / {desc[i]}")
    for cname, c in CONSTANTS:
        for i in np.flatnonzero(close(vals / c))[:2]:
            found.append(f"{target:.8g} = {desc[i]} / {cname}")
        for i in np.flatnonzero(close(vals * c))[:2]:
            found.append(f"{target:.8g} = {desc[i]} x {cname}")
        for i in np.flatnonzero(close(c / vals))[:2]:
            found.append(f"{target:.8g} = {cname} / {desc[i]}")
    if len(found) < limit and len(vals) <= 3000:
        with np.errstate(all="ignore"):
            quot = vals[:, None] / vals[None, :]
            prod = vals[:, None] * vals[None, :]
        for i, j in zip(*np.nonzero(close(quot)), strict=True):
            if i != j:
                found.append(f"{target:.8g} = {desc[i]} / {desc[j]}")
            if len(found) >= limit * 2:
                break
        for i, j in zip(*np.nonzero(close(prod)), strict=True):
            if i < j:
                found.append(f"{target:.8g} = {desc[i]} x {desc[j]}")
            if len(found) >= limit * 3:
                break
    return found[:limit]


def _packed12_guesses(buf: np.ndarray, start: int, max_values: int) -> list[TypeGuess]:
    """Two signed 12-bit values in every 3 bytes, in the two usual nibble orders."""
    out: list[TypeGuess] = []
    for align in range(3):
        n = min(max_values // 2, (len(buf) - align) // 3)
        if n < 16:
            continue
        b = buf[align : align + 3 * n].reshape(n, 3).astype(np.int64)
        layouts = {
            "packed12 (low byte, shared nibbles, low byte)": (
                b[:, 0] | ((b[:, 1] & 0x0F) << 8),
                b[:, 2] | ((b[:, 1] & 0xF0) << 4),
            ),
            "packed12 (big-endian nibbles)": ((b[:, 0] << 4) | (b[:, 1] >> 4), ((b[:, 1] & 0x0F) << 8) | b[:, 2]),
        }
        for name, (v1, v2) in layouts.items():
            r = []
            for v in (v1, v2):
                v = np.where(v >= 2048, v - 4096, v).astype(np.float64)
                r.append(_roughness(v))
            rough = float(max(r))
            if rough < 0.5:
                first = tuple(float(x) for pair in zip(v1[:3], v2[:3], strict=True) for x in pair)
                out.append(TypeGuess(name, start + align, 3, rough, first))
    return out


@dataclass(frozen=True)
class DeltaLayout:
    """Samples stored as 16-bit steps from the previous sample, as instrument formats often keep them."""

    offset: int
    order: str  # ">" or "<"
    tag: int | None  # segment marker byte, when steps come in [tag, count] segments
    values: int
    segments: int
    escapes: int
    end: int
    first: tuple[float, ...]

    def describe(self) -> str:
        order = "big-endian" if self.order == ">" else "little-endian"
        esc = "80 00" if self.order == ">" else "00 80"
        how = (
            f"segments of [0x{self.tag:02x}, count byte] each followed by count {order} int16 steps"
            if self.tag is not None
            else f"{order} int16 steps with no segment headers"
        )
        first = ", ".join(f"{v:.6g}" for v in self.first)
        return (
            f"  delta-coded from 0x{self.offset:x}: {how}; each step adds to the previous value, and the step -32768 "
            f"(bytes {esc}) means the next 4 bytes are a {order} int32 holding the value itself. "
            f"{self.values} values"
            + (f" in {self.segments} segments" if self.tag is not None else "")
            + f", {self.escapes} absolute value{'' if self.escapes == 1 else 's'}, ending at 0x{self.end:x}; first values {first}"
        )


def _delta_walk(
    data: bytes, pos: int, end: int, order: str, tag: int | None, max_values: int, limit: int | None = None
) -> DeltaLayout | None:
    """Walk a step stream from `pos`. It may run past the region's `end` (entropy regions split real streams) up to
    `limit`, but must cover most of the region."""
    import struct

    region_end, end = end, len(data) if limit is None else limit

    h = struct.Struct(order + "h")
    i4 = struct.Struct(order + "i")
    start, acc = pos, 0
    out: list[int] = []
    segments = escapes = 0
    jumps: list[int] = []
    first_bytes: list[int] = []

    def step(p: int) -> int:
        nonlocal acc, escapes
        d = h.unpack_from(data, p)[0]
        first_bytes.append(data[p])
        if d == -32768:
            if p + 6 > end:
                return -1
            new = i4.unpack_from(data, p + 2)[0]
            if out:
                jumps.append(abs(new - acc))
            acc = new
            escapes += 1
            p += 6
        else:
            acc += d
            p += 2
        out.append(acc)
        return p

    if tag is not None:
        while pos + 2 <= end and data[pos] == tag and len(out) < max_values:
            count = data[pos + 1]
            if count == 0:
                break
            p = pos + 2
            for _ in range(count):
                if p + 2 > end:
                    return None
                p = step(p)
                if p < 0:
                    return None
            pos = p
            segments += 1
        if segments < 3 or len(out) < 32:
            return None
        if first_bytes.count(tag) > 0.3 * len(first_bytes):
            return None  # the "marker" is just the high byte every sample shares: plain 16-bit samples
    else:
        if h.unpack_from(data, pos)[0] != -32768:
            return None  # an unsegmented stream is only trusted when it opens on an absolute value
        while pos + 2 <= end and len(out) < max_values:
            p = step(pos)
            if p < 0:
                break
            pos = p
        if len(out) < 32:
            return None
    # The walk must cover most of the region, or leave only padding in it.
    rest = data[pos:region_end]
    if rest.strip(b"\x00") and (min(pos, region_end) - start) < 0.8 * (region_end - start):
        return None
    vals = np.array(out, dtype=np.float64)
    steps = np.abs(np.diff(vals))
    if len(steps) and float(np.mean(steps < 4096)) < (0.6 if tag is not None else 0.85):
        return None  # recorded signals change by small steps; bytes of other data read as steps do not
    spread = float(vals.max() - vals.min()) or 1.0
    if jumps and max(jumps) > 0.5 * spread and tag is None:
        return None  # absolute values that jump far from the running sum: not a step stream
    return DeltaLayout(start, order, tag, len(out), segments, escapes, pos, tuple(float(v) for v in out[:6]))


def delta_layouts(
    data: bytes, start: int, end: int, search: int = 16, max_values: int = 2_000_000
) -> list[DeltaLayout]:
    """Look for 16-bit delta coding (with or without [tag, count] segments) near the start of a region."""
    end = min(end, len(data))
    found: dict[tuple[int, str, int | None], DeltaLayout] = {}
    for pos in range(start, min(end - 8, start + search)):
        for order in (">", "<"):
            tags: list[int | None] = [None]
            if data[pos] != 0 and data[pos + 1] != 0:
                tags.insert(0, data[pos])
            for tag in tags:
                lay = _delta_walk(data, pos, end, order, tag, max_values)
                if lay is not None:
                    found.setdefault((lay.end, order, tag), lay)
    # Segmented layouts are strong evidence (a chain of markers); a plain stream is only offered when none exists.
    segmented = [d for d in found.values() if d.tag is not None]
    pool = segmented or list(found.values())
    return sorted(pool, key=lambda d: (-d.segments, -d.values))[:2]


def series_start(data: bytes, guess: TypeGuess, floor: int = 0) -> int:
    """How far back a float series a guess found keeps going. Entropy splits one stream into several regions when the
    signal goes quiet, so the region a guess comes from can start well after the samples do. Steps back one record at
    a time while the values stay plausible floats of the same size; padding (zeros) or bytes of other data (tiny,
    huge or not-a-number values) end the walk. Integer types are left alone: every byte pair is a valid integer."""
    code = dict(GUESS_TYPES).get(guess.kind)
    if code is None or not guess.kind.startswith("f"):
        return guess.offset
    dt = np.dtype(code)
    stride = guess.stride
    ahead = min(256, (len(data) - guess.offset) // stride)
    if ahead < 16:
        return guess.offset

    def at(off: int) -> float:
        with np.errstate(all="ignore"):
            return float(np.frombuffer(data, dtype=dt, count=1, offset=off)[0])

    known = np.array([at(guess.offset + i * stride) for i in range(ahead)])
    if not np.isfinite(known).all():
        return guess.offset
    big = min(1e15, 1e6 * (float(np.max(np.abs(known))) or 1.0))  # chromatogram peaks reach 1000x the baseline
    off = earliest = guess.offset
    zeros = 0
    while off - stride >= floor:
        v = at(off - stride)
        if not np.isfinite(v) or abs(v) > big or 0 < abs(v) < 1e-30:
            break
        zeros = zeros + 1 if v == 0 else 0
        if zeros >= 8:
            break  # padding before the samples
        off -= stride
        if v != 0:
            earliest = off
    return earliest
