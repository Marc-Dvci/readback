"""The decode loop: the model proposes a reader, the sandbox runs it, the checks judge it, and the model fixes it.

One model call is one turn. A turn may ask to look at bytes (a `probe` block), send a reader (a `python` block),
or both. The loop stops when a reader reproduces every check and passes the structure checks, or when the time
budget runs out. Nothing the model says is trusted: only the run of its code counts.
"""

from __future__ import annotations

import hashlib
import json
import re
import textwrap
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import axis, bytescan, ksy
from .checks import Check, Printed, Report, compare, copied_values, is_number_text
from .llm import LLM, Completion, EmptyAnswer, LLMError
from .output import ReaderOutput
from .sandbox import RunResult, run_reader

Event = dict[str, Any]
Emit = Callable[[Event], None]

SYSTEM_PROMPT = """You are Readback, a reverse engineer of binary file formats.

A user has a file that no current software can open, and a few values they can still see (on a printed report, a \
photo of the old program's screen, or in notes). Your job: write a Python reader that decodes the file so that its \
output reproduces every one of those values. The reader will then decode every other file of the same format, \
with no model involved, so it must read the structure, not the values.

You work in fast cycles: write a reader, see what it reproduces, fix it. Keep each answer short: one or two \
sentences on what you change and why, then the blocks. Scripts stay under 60 lines; probes ask for at most 12 \
items.

1. A probe, to look at the bytes (JSON, any of these keys):
```probe
{"hexdump": [[offset, length]], "decode": [[offset, "f8le", 16]], "types": [[offset, length]], "find_number": ["820.383"], "find_text": ["DD-ALK6B"]}
```
decode shows values of one type from an offset (types: i1 u1 i2le i2be u2le u2be i4le i4be u4le u4be f4le f4be \
f8le f8be i8le i8be). types ranks the plain sample types for a byte range by how smooth a series they give, and \
reports delta coding (each 16-bit value a step from the previous sample, often in segments with a small header) \
when the bytes follow it. find_number searches 16/32/64-bit integers and floats in both byte orders; find_text searches \
ASCII and UTF-16.

2. A script, to test a hypothesis by running code on the bytes. It runs with `data` (the file's bytes) and you get \
back what it prints. Use it to try data types, offsets, record sizes and scale factors, and to compare decoded \
numbers with the values the user saw (ratios, differences):
```script
import struct
vals = struct.unpack_from("<10d", data, 0x1800)
print(vals)
```

3. A complete reader:
```python
import struct

def read(data: bytes) -> dict:
    ...
    return {
        "fields": {"sample": "...", "rate_hz": 20000.0},
        "tables": {"signal": {"columns": ["time_min", "value"], "rows": [[0.0, 1.25], [0.0067, 1.31]]}},
        "spans": [[0, 256, "header"], [256, 4096, "samples"]],
    }
```

Rules:
- Work by running code, not by decoding hex in your head: test each idea with a script, then put what works into \
the reader. Send a reader as soon as you have one; send it in every answer once it exists. Do not repeat a probe.
- read(data) receives the whole file as bytes. Return "fields" (every header value you decode, as numbers or text) \
and "tables" (one row per sample or record; put the axis, such as time or wavelength, in its own column, in the \
same row as the value). "spans" (optional) marks byte ranges you understood.
- Use the Python standard library only (struct, math, datetime, re, zlib, ...). No files, no network.
- Every value must come from the bytes. Never write a value from the user's checks into the code: such a reader is \
refused.
- Give numbers in the units the user sees: apply the scale factors, offsets and units the file stores. Axes are \
often stored as a start and an end (or a step) in other units, such as milliseconds. Keep text as it is stored.
- Each reader runs at once on the file; you get back which checks matched, with hints for the others. Build on your \
best reader so far, and change one hypothesis at a time.
"""

BLOCK = re.compile(r"```(python|py|probe|json|script)[^\n]*\n(.*?)```", re.DOTALL)
KSY_BLOCK = re.compile(r"```(yaml|yml|ksy)?[^\n]*\n(.*?)```", re.DOTALL)
KSY_TURNS = 8  # tries at a .ksy after a verified reader: each is a second or two at Ultra-fast speed
KSY_PROMPT = """The reader is verified: every check matched.

Now describe the same layout as a Kaitai Struct spec (.ksy), so the format can be read from any language. Send it \
in a ```yaml block. It is compiled with kaitai-struct-compiler 0.11 and run on the file.

- meta: id (snake_case) and endian.
- seq for consecutive fields from offset 0; instances with pos for values at fixed offsets.
- Text: type str with size and encoding, or a small user type for length-prefixed text.
- Arrays: repeat: expr with repeat-expr, or repeat: eos when the stream ends exactly after the last item.
- Describe what is stored (raw values, counts, scale factors). Do not compute time axes or physical units.
- Cover every byte range your reader reads, at the same offsets your reader uses.
- Data that starts at an offset your reader knows: an instance with pos: and that offset, not padding in seq. If
  it runs to the end of the file, count the items: repeat-expr: (_io.size - offset) / 8 (whole items only).
- When the header stores a count or a length, use it for repeat-expr or size instead of looking for a terminator.
- Kaitai details that often fail: integer types are u1 u2 u4 u8 s1 s2 s4 s8, floats f4 f8, with be or le to set
  the byte order (there is no u3: use size: 3, or b24); the rest of a stream is size-eos: true; the stream length
  in expressions is _io.size; / divides integers (there is no // and no len()); single-byte text uses encoding
  ISO-8859-1 (ASCII fails on bytes over 127); there is no peek in expressions; an array that ends at a terminator
  uses repeat: until with a condition on the element just read (`_`), or lives in a sized substream (a field with
  size: and a type whose seq uses repeat: eos)."""
MAX_CONTEXT_CHARS = 140_000
FEEDBACK_LIMIT = 9000


@dataclass
class Budget:
    seconds: float = 180.0
    max_turns: int = 150


@dataclass
class Attempt:
    n: int
    turn: int
    code: str
    run: RunResult
    report: Report | None
    copied: list[str]
    held_ok: bool | None = None  # the value kept back from the model, once every shown value matches

    @property
    def score(self) -> tuple[int, int]:
        if self.copied or not self.run.ok or self.report is None:
            return (-1, 0)
        return self.report.score()


@dataclass
class RunState:
    run_id: str
    verified: bool = False
    reason: str = ""
    turns: int = 0
    attempts: list[Attempt] = field(default_factory=list)
    best: Attempt | None = None
    model_seconds: float = 0.0
    completion_tokens: int = 0
    prompt_tokens: int = 0
    started: float = 0.0
    finished: float = 0.0
    served_models: dict[str, int] = field(default_factory=dict)
    ksy: str | None = None
    scripts: int = 0
    verified_at: float = 0.0

    @property
    def seconds(self) -> float:
        return (self.finished or time.perf_counter()) - self.started


THINK = re.compile(r"<think>.*?(</think>|$)", re.DOTALL)


def parse_blocks(text: str) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    """Return (readers, probe requests, problems). Reasoning a model prints in <think> tags is skipped."""
    codes, probes, problems, _ = parse_all(text)
    return codes, probes, problems


def parse_all(text: str) -> tuple[list[str], list[dict[str, Any]], list[str], list[str]]:
    """Return (readers, probe requests, problems, scripts). Python without read() counts as a script."""
    text = THINK.sub("", text)
    codes: list[str] = []
    probes: list[dict[str, Any]] = []
    problems: list[str] = []
    scripts: list[str] = []
    for lang, body in BLOCK.findall(text):
        if lang == "script" or (lang in ("python", "py") and "def read" not in body):
            if body.strip():
                scripts.append(body.strip() + "\n")
        elif lang in ("python", "py"):
            if "def read" in body:
                codes.append(body.strip() + "\n")
        else:
            try:
                req = json.loads(body)
            except json.JSONDecodeError as e:
                problems.append(f"the probe block is not valid JSON ({e.msg})")
                continue
            if isinstance(req, dict):
                probes.append(req)
            else:
                problems.append("the probe block must be a JSON object")
    return codes, probes, problems, scripts


SCRIPT_OUTPUT_LIMIT = 4000


def script_reader(script: str) -> str:
    """Wrap a script as a reader whose output is what it prints."""
    return "def read(data):\n" + textwrap.indent(script, "    ") + "\n    return {}\n"


def run_probe(data: bytes, req: dict[str, Any], limit: int = 6000) -> str:
    out: list[str] = []
    for item in list(req.get("hexdump", []))[:6]:
        try:
            off = bytescan.parse_offset(item[0])
            length = min(1024, max(1, bytescan.parse_offset(item[1]) if len(item) > 1 else 256))
        except (ValueError, TypeError, IndexError):
            out.append(f"hexdump {item!r}: give [offset, length]")
            continue
        out.append(f"hexdump at 0x{off:x}, {length} bytes:\n{bytescan.hexdump(data, off, length)}")
    for item in list(req.get("decode", []))[:6]:
        out.append(decode_view(data, item))
    for item in list(req.get("types", []))[:3]:
        try:
            a = bytescan.parse_offset(item[0])
            b = min(len(data), a + bytescan.parse_offset(item[1])) if len(item) > 1 else len(data)
        except (ValueError, TypeError, IndexError):
            out.append(f"types {item!r}: give [offset, length]")
            continue
        out.append(f"types for 0x{a:x}-0x{b:x}:\n" + bytescan.describe_guesses(bytescan.guess_types(data, a, b)))
        out += [lay.describe() for lay in bytescan.delta_layouts(data, a, b)]
    for v in list(req.get("find_number", []))[:8]:
        s = str(v)
        try:
            p = Printed.parse(s)
        except ValueError:
            out.append(f"find_number {s!r}: not a number")
            continue
        hits = bytescan.locate_number(data, p.value, p.tol)
        out.append(
            f"find_number {s}: "
            + (
                ", ".join(f"0x{h.offset:x} as {h.encoding} ({h.value:.10g})" for h in hits[:24])
                or "not stored as a plain number"
            )
        )
    for v in list(req.get("find_text", []))[:8]:
        hits = bytescan.locate_text(data, str(v))
        out.append(
            f"find_text {str(v)!r}: " + (", ".join(f"0x{h.offset:x} ({h.encoding})" for h in hits) or "not found")
        )
    text = "\n\n".join(out) or "empty probe: use hexdump, decode, find_number or find_text"
    return text[:limit]


DECODE_TYPES = {
    "i1": "<i1",
    "u1": "<u1",
    "i2le": "<i2",
    "i2be": ">i2",
    "u2le": "<u2",
    "u2be": ">u2",
    "i4le": "<i4",
    "i4be": ">i4",
    "u4le": "<u4",
    "u4be": ">u4",
    "f4le": "<f4",
    "f4be": ">f4",
    "f8le": "<f8",
    "f8be": ">f8",
    "i8le": "<i8",
    "i8be": ">i8",
}


def decode_view(data: bytes, item: Any) -> str:
    """Values of one type from an offset, with their offsets."""
    import numpy as np

    try:
        off = bytescan.parse_offset(item[0])
        kind = str(item[1]).lower()
        count = min(64, max(1, int(item[2]) if len(item) > 2 else 16))
        dtype = np.dtype(DECODE_TYPES[kind])
    except (ValueError, TypeError, IndexError, KeyError):
        return f"decode {item!r}: give [offset, type, count] with a type from {', '.join(DECODE_TYPES)}"
    end = min(len(data), off + count * dtype.itemsize)
    n = max(0, (end - off) // dtype.itemsize)
    if off >= len(data) or n == 0:
        return f"decode at 0x{off:x}: past the end of the file ({len(data)} bytes)"
    vals = np.frombuffer(data[off : off + n * dtype.itemsize], dtype=dtype)
    cells = [f"0x{off + i * dtype.itemsize:x}: {float(v):.8g}" for i, v in enumerate(vals)]
    return f"decode at 0x{off:x} as {kind}, {n} values:\n" + "\n".join(
        "  " + "   ".join(cells[i : i + 4]) for i in range(0, n, 4)
    )


def probe_key(req: dict[str, Any]) -> str:
    return json.dumps(req, sort_keys=True, default=str)


def locate_checks(data: bytes, checks: list[Check]) -> dict[str, list[str]]:
    """Where each check value is stored as a plain number or text: a head start that costs no model call."""
    found: dict[str, list[str]] = {}
    for c in checks:
        texts: list[str] = []
        nums: list[str] = []
        if c.kind == "text":
            texts = [c.value]
        elif c.kind in ("number", "count"):
            nums = [c.value]
        elif c.kind == "point":
            nums = [c.x, c.y]
        else:
            for v in c.values:
                (nums if is_number_text(v) else texts).append(v)
        hits: list[str] = []
        for t in texts:
            hits += [f"{t!r} at 0x{h.offset:x} ({h.encoding})" for h in bytescan.locate_text(data, t, limit=4)]
        for v in nums:
            p = Printed.parse(v)
            hits += [f"{v} at 0x{h.offset:x} as {h.encoding}" for h in bytescan.locate_number(data, p.value, p.tol, 3)]
        found[c.label()] = hits[:10]
    return found


def first_message(name: str, data: bytes, checks: list[Check], hints: list[str], located: dict[str, list[str]]) -> str:
    lines = [bytescan.summary(data, name), "", "What the user can still see (the checks your reader must reproduce):"]
    for c in checks:
        lines.append(f"- {c.label()}" + (f"  ({c.note})" if c.note else ""))
    if hints:
        lines += ["", "What the user knows from elsewhere (not checked):"] + [f"- {h}" for h in hints]
    lines += ["", "Where check values are stored as plain numbers or text (a value may also be scaled or encoded):"]
    for label, hits in located.items():
        lines.append(f"- {label}: " + ("; ".join(hits) if hits else "not stored as a plain number or text"))
    lines += ["", "Sample types that give a smooth series in the largest data regions (smooth = likely right):"]
    data_regions = sorted(
        (r for r in bytescan.regions(data) if r[2] in ("low-entropy", "high-entropy")),
        key=lambda r: r[1] - r[0],
        reverse=True,
    )
    for start, end, _ in data_regions[:2]:
        if end - start >= 512:
            lines.append(f"Region 0x{start:x}-0x{end:x}:")
            guesses = bytescan.guess_types(data, start, end)
            lines.append(bytescan.describe_guesses(guesses))
            if guesses and guesses[0].roughness <= 0.5:
                top = guesses[0]
                begin = bytescan.series_start(data, top)
                if begin < top.offset - 64:
                    count = (len(data) - begin) // top.stride
                    lines.append(
                        f"  the {top.kind} series runs on before this region: it starts at 0x{begin:x} (where the "
                        f"values stop following it), about {count} values to the end of the file"
                    )
    deltas: dict[int, str] = {}
    for start, end, _ in data_regions[:6]:
        if end - start >= 256:
            for lay in bytescan.delta_layouts(data, start, end):
                deltas.setdefault(lay.offset, lay.describe())
    if deltas:
        lines += ["", "Delta-coded sample layouts found (checked byte by byte: each walk covers its region):"]
        lines += list(deltas.values())[:2]
    lines += ["", "Start: run a script or a probe if you need to, or send a first reader."]
    return "\n".join(lines)


def coverage_text(ranges: list[tuple[int, int]], size: int) -> str:
    read = sum(b - a for a, b in ranges)
    gaps: list[tuple[int, int]] = []
    pos = 0
    for a, b in ranges:
        if a > pos:
            gaps.append((pos, a))
        pos = max(pos, b)
    if pos < size:
        gaps.append((pos, size))
    gaps.sort(key=lambda g: g[1] - g[0], reverse=True)
    pct = 100.0 * read / size if size else 0.0
    unread = ", ".join(f"0x{a:x}-0x{b:x} ({b - a} bytes)" for a, b in gaps[:4])
    return f"Bytes read by the reader: {read} of {size} ({pct:.1f} %)." + (
        f" Largest unread: {unread}." if gaps else ""
    )


def stored_numbers_note(attempt: Attempt, data: bytes) -> str:
    """For each factor, offset, step or start the checks solved, the numbers in the file that make it."""
    if attempt.report is None:
        return ""
    lines: list[str] = []
    for f in attempt.report.findings():
        wanted: list[tuple[str, float]] = []
        if f.kind == "scale":
            wanted = [("factor", f.a)]
        elif f.kind == "linear":
            wanted = [("scale", f.a), ("offset", f.b)]
        elif f.kind == "offset":
            wanted = [("offset", f.b)]
        elif f.kind == "axis":
            wanted = [("axis step", f.a), ("axis start", f.b)]
        for label, value in wanted:
            if value == 0:
                continue
            ways = bytescan.explain_number(data, value, rel=f.rel)
            if ways:
                lines.append(f"- {label} {value:.8g} for {f.column!r}: " + "; ".join(ways))
    if not lines:
        return ""
    return "Numbers stored in the file that make what the checks solved (the first is usually right):\n" + "\n".join(
        lines
    )


def feedback(attempt: Attempt, size: int, extra_names: list[str]) -> str:
    r = attempt.run
    head = f"Reader attempt {attempt.n}:"
    if attempt.copied:
        return (
            f"{head} refused. It carries values in its code instead of reading them: {', '.join(attempt.copied)}. "
            "Decode them from the bytes instead."
        )
    if not r.ok:
        msg = f"{head} it failed.\n{_clean_traceback(r.error)}"
        if r.printed:
            msg += f"\nPrinted:\n{r.printed[-1500:]}"
        return msg[:FEEDBACK_LIMIT]
    assert attempt.report is not None
    parts = [
        f"{head} it ran in {r.seconds:.2f} s.",
        attempt.report.to_text(),
        "",
        "Output (first rows):",
        r.main.describe(),
        "",
        coverage_text(r.coverage[0], size),
    ]
    decoded_extra = [n for n, o in zip(extra_names, r.outputs[1:], strict=False) if o is not None]
    if decoded_extra:
        parts.append(f"It also decoded the user's other files: {', '.join(decoded_extra)}.")
    if r.printed:
        parts += ["Printed:", r.printed[-1500:]]
    return "\n".join(parts)[:FEEDBACK_LIMIT]


def _clean_traceback(text: str) -> str:
    keep = [ln for ln in text.splitlines() if "sandbox_runner.py" not in ln and "Traceback (most recent" not in ln]
    return "\n".join(keep[-14:])


HELD_MESSAGE = (
    "This reader reproduces every value you were shown, but not a value the user kept back from you. A reader that "
    "reads the file reproduces that one too; this one fits the values it was shown. Read the type, offsets, scale, "
    "start and step from the file itself instead of choosing numbers that make the shown values match."
)


def split_holdout(checks: list[Check]) -> tuple[list[Check], list[Check]]:
    """Keep one value back from the model: a readout of the curve when there are three or more, else a table row when
    there are two or more, else the last value when there are three values or more. The reader must reproduce it
    without the model ever seeing it, so a reader tuned to the values it was shown fails."""
    points = [i for i, c in enumerate(checks) if c.kind == "point"]
    rows = [i for i, c in enumerate(checks) if c.kind == "row"]
    if len(points) >= 3:
        i = points[-1]
    elif len(rows) >= 2:
        i = rows[-1]
    elif len(checks) >= 3:
        i = len(checks) - 1
    else:
        return list(checks), []
    return [c for j, c in enumerate(checks) if j != i], [checks[i]]


class Counter:
    """Attempt numbers shared by racing lanes, so every reader in a run has its own number."""

    def __init__(self) -> None:
        self._n = 0
        self._lock = threading.Lock()

    def next(self) -> int:
        with self._lock:
            self._n += 1
            return self._n


class DecodeRun:
    """One decode: a file, its checks, a model and a budget. Emits events as it goes."""

    def __init__(
        self,
        run_id: str,
        path: Path,
        checks: list[Check],
        hints: list[str],
        llm: LLM,
        budget: Budget | None = None,
        extra_files: list[Path] | None = None,
        emit: Emit | None = None,
        clock: Callable[[], float] = time.perf_counter,
        ksy_turns: int = KSY_TURNS,
        think_tokens: int = 4000,
        lanes: int = 1,
        lane_llms: list[LLM] | None = None,
        blind: bool = False,
        holdout: bool = True,
    ) -> None:
        self.ksy_turns = ksy_turns
        self.lanes = max(1, lanes)
        self.lane_llms = lane_llms
        self.blind = blind
        self.stop: threading.Event | None = None
        self.counter: Counter | None = None
        self.lane_id = 0
        self.messages: list[dict[str, str]] = []
        self.think_tokens = think_tokens
        self.need_think = False
        self.seen_probes: dict[str, int] = {}
        self.seen_scripts: dict[str, int] = {}
        self.axis_notes: set[str] = set()
        self.last_nudge = 0
        self.repeats = 0
        self.stall = 0
        self.path = path
        self.data = path.read_bytes()
        self.checks = checks
        self.holdout = holdout
        self.visible, self.held = split_holdout(checks) if holdout else (list(checks), [])
        self.hints = hints
        self.llm = llm
        self.budget = budget or Budget()
        self.extra_files = extra_files or []
        self.emit_fn = emit
        self.clock = clock
        self.state = RunState(run_id)
        self.events: list[Event] = []

    def emit(self, event: Event) -> None:
        event = {"t": round(self.clock() - self.state.started, 3), **event}
        self.events.append(event)
        if self.emit_fn:
            self.emit_fn(event)

    def run(self) -> RunState:
        st = self.state
        st.started = self.clock()
        self.emit(
            {
                "type": "start",
                "run_id": st.run_id,
                "file": {
                    "name": self.path.name,
                    "size": len(self.data),
                    "sha256": hashlib.sha256(self.data).hexdigest(),
                },
                "checks": [c.to_dict() for c in self.checks],
                "hints": self.hints,
                "model": self.llm.name,
                "budget_s": self.budget.seconds,
                "extra_files": [p.name for p in self.extra_files],
                "lanes": self.lanes,
                "blind": self.blind,
                "held_out": [i for i, c in enumerate(self.checks) if c in self.held],
            }
        )
        located = locate_checks(self.data, self.visible)
        self.emit(
            {
                "type": "scan",
                "regions": bytescan.regions(self.data),
                "strings": [[h.offset, h.encoding, str(h.value)[:60]] for h in bytescan.strings(self.data, limit=80)],
                "located": located,
            }
        )
        winner: DecodeRun = self
        if self.lanes == 1:
            self.messages = self._opening(located)
            try:
                self._loop(self.messages)
            except LLMError as e:
                st.reason = f"model error: {e}"
                self.emit({"type": "error", "message": st.reason})
        else:
            winner = self._race(located)
        st.finished = self.clock()
        if not st.reason:
            st.reason = "every check reproduced" if st.verified else "time budget spent before every check matched"
        best = st.best
        self.emit(
            {
                "type": "verdict",
                "verified": st.verified,
                "reason": st.reason,
                "best_attempt": best.n if best else None,
                "matched": (best.report.matched + (1 if best.held_ok else 0)) if best and best.report else 0,
                "total": len(self.checks),
                "turns": st.turns,
                "attempts": len(st.attempts),
                "scripts": st.scripts,
                "seconds": round(st.seconds, 2),
                "model_seconds": round(st.model_seconds, 2),
                "completion_tokens": st.completion_tokens,
                "prompt_tokens": st.prompt_tokens,
                "served_models": st.served_models,
                "lanes": self.lanes,
                "winner_lane": getattr(winner, "lane_id", None) if self.lanes > 1 else None,
            }
        )
        if st.verified and self.ksy_turns and ksy.available():
            started = self.clock()
            try:
                winner.state.best = st.best
                winner._ksy_phase(winner.messages)
                st.ksy = winner.state.ksy
            except LLMError as e:
                self.emit({"type": "error", "message": f"model error while writing the .ksy: {e}"})
            self.emit({"type": "ksy_done", "ok": st.ksy is not None, "seconds": round(self.clock() - started, 2)})
        return st

    def _opening(self, located: dict[str, list[str]]) -> list[dict[str, str]]:
        """The first two messages. Blind: no file name and no hints, only the bytes and the user's values."""
        name = "file" if self.blind else self.path.name
        hints = [] if self.blind else self.hints
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": first_message(name, self.data, self.visible, hints, located)},
        ]

    def _race(self, located: dict[str, list[str]]) -> DecodeRun:
        """Several independent attempts on the same file, at different temperatures, sharing the time budget. The
        first reader that every check verifies wins and the others stop after their current turn."""
        st = self.state
        stop = threading.Event()
        counter = Counter()
        lock = threading.Lock()
        runs: list[DecodeRun] = []
        for k in range(self.lanes):
            llm = self.lane_llms[k] if self.lane_llms and k < len(self.lane_llms) else self.llm

            def forward(ev: Event, k: int = k) -> None:
                with lock:
                    ev = {**ev, "lane": k}
                    self.events.append(ev)
                    if self.emit_fn:
                        self.emit_fn(ev)

            lane = DecodeRun(
                st.run_id,
                self.path,
                self.checks,
                self.hints,
                llm,
                self.budget,
                self.extra_files,
                forward,
                self.clock,
                ksy_turns=self.ksy_turns,
                think_tokens=self.think_tokens,
                blind=self.blind,
                holdout=self.holdout,
            )
            lane.lane_id = k
            lane.stop = stop
            lane.counter = counter
            lane.state.started = st.started
            lane.messages = lane._opening(located)
            runs.append(lane)

        def work(lane: DecodeRun) -> None:
            try:
                lane._loop(lane.messages)
            except LLMError as e:
                lane.state.reason = f"model error: {e}"
                lane.emit({"type": "error", "message": lane.state.reason})
            if lane.state.verified:
                stop.set()

        threads = [threading.Thread(target=work, args=(r,), daemon=True) for r in runs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        verified = [r for r in runs if r.state.verified]
        if verified:
            winner = min(verified, key=lambda r: r.state.verified_at)
        else:
            winner = max(runs, key=lambda r: r.state.best.score if r.state.best else (-2, 0))
        st.verified = bool(verified)
        st.best = winner.state.best
        st.attempts = [a for r in runs for a in r.state.attempts]
        st.turns = sum(r.state.turns for r in runs)
        st.scripts = sum(r.state.scripts for r in runs)
        st.model_seconds = sum(r.state.model_seconds for r in runs)
        st.completion_tokens = sum(r.state.completion_tokens for r in runs)
        st.prompt_tokens = sum(r.state.prompt_tokens for r in runs)
        for r in runs:
            for m, c in r.state.served_models.items():
                st.served_models[m] = st.served_models.get(m, 0) + c
        if not verified and all(r.state.reason.startswith("model error") for r in runs):
            st.reason = runs[0].state.reason
        return winner

    def _time_left(self) -> float:
        return self.budget.seconds - (self.clock() - self.state.started)

    def _loop(self, messages: list[dict[str, str]]) -> None:
        st = self.state
        while st.turns < self.budget.max_turns and self._time_left() > 0:
            if self.stop is not None and self.stop.is_set():
                return
            st.turns += 1
            n = st.turns
            if n == 2:
                self.need_think = self.think_tokens > 0
            try:
                comp = self._call(messages, n, "decode")
            except EmptyAnswer as e:
                self.emit({"type": "empty", "n": n, "message": str(e)})
                messages[-1] = {
                    "role": "user",
                    "content": messages[-1]["content"] + "\n\nAnswer now with a probe or a complete reader; keep "
                    "the reasoning short.",
                }
                continue
            codes, probes, problems, scripts = parse_all(comp.text)
            replies: list[str] = list(problems)
            fresh = 0
            for script in scripts[:3]:
                key = script.strip()
                if key in self.seen_scripts:
                    replies.append(
                        f"You ran this exact script in turn {self.seen_scripts[key]}; its output is above. "
                        "Change the hypothesis, or write the reader."
                    )
                    continue
                fresh += 1
                self.seen_scripts[key] = n
                replies.append(self._script(script, n))
            for req in probes:
                key = probe_key(req)
                if key in self.seen_probes:
                    replies.append(
                        f"You sent this probe in turn {self.seen_probes[key]}: its result is above. "
                        "Write a reader from what you know."
                    )
                    continue
                fresh += 1
                self.seen_probes[key] = n
                result = run_probe(self.data, req)
                self.emit({"type": "probe", "n": n, "request": req, "result": result})
                replies.append("Probe result:\n" + result)
            if codes:
                previous_best = st.best.score if st.best else None
                previous_best_attempt = st.best
                attempt = self._attempt(codes[-1], n)
                replies.append(feedback(attempt, len(self.data), [p.name for p in self.extra_files]))
                if attempt.held_ok is False:
                    replies.append(HELD_MESSAGE)
                    self.need_think = True
                stored = stored_numbers_note(attempt, self.data)
                if stored:
                    replies.append(stored)
                solved = self._axis_note(attempt)
                if solved:
                    replies.append(solved)
                if st.verified:
                    return
                replies.append(self._progress_note(attempt, previous_best, previous_best_attempt))
            if comp.finish_reason == "length":
                replies.append(
                    f"Your answer was cut off at the length limit ({comp.completion_tokens} tokens), so any block "
                    "left open was not run. Keep answers short: scripts under 60 lines, at most 12 items per probe."
                )
            elif not codes and not probes and not scripts:
                replies.append(
                    "No block found. Send a ```script``` to test an idea, a ```probe```, or a complete ```python``` "
                    "reader."
                )
            if not codes and not fresh and (scripts or probes):
                # Only repeats: keep them out of the conversation, so copies do not pile up, and think next turn.
                messages.pop()
                self.repeats += 1
                self.need_think = True
                self.emit({"type": "repeat", "n": n})
                messages[-1] = {
                    "role": "user",
                    "content": messages[-1]["content"] + "\n\nYou repeated an earlier step. Take a new hypothesis.",
                }
                continue
            if not codes and st.best is None and n >= 6 and n - self.last_nudge >= 6:
                # Scripts alone never verify: the checks and the solvers only help once a reader runs.
                self.last_nudge = n
                replies.append(
                    "No reader has run yet. Send a complete ```python``` reader now with what you know, even if parts "
                    "are guesses: each reader is checked at once, and code then works out the axis and the scale "
                    "from the user's values."
                )
            left = self._time_left()
            replies.append(f"Time left: {max(0.0, left):.0f} s.")
            messages.append({"role": "user", "content": "\n\n".join(replies)})

    def _axis_note(self, attempt: Attempt) -> str:
        """When the points miss, try the axis and scale pairs the header stores (once per distinct answer)."""
        if attempt.report is None or attempt.run.main is None or self.state.verified:
            return ""
        missed = [r.check for r in attempt.report.results if not r.matched and r.check.kind == "point"]
        if len(missed) < 2:
            return ""
        text = axis.note(self.data, attempt.run.main, missed)
        if not text or text in self.axis_notes:
            return ""
        self.axis_notes.add(text)
        self.emit({"type": "solver", "n": attempt.turn, "text": text})
        return text

    def _script(self, script: str, n: int) -> str:
        """Run an analysis script on the bytes and return what it printed."""
        run = run_reader(script_reader(script), [self.path], timeout=20)
        printed = (run.printed or "").strip()
        if len(printed) > SCRIPT_OUTPUT_LIMIT:
            printed = printed[:SCRIPT_OUTPUT_LIMIT] + f"\n... ({len(run.printed)} characters, cut)"
        error = _clean_traceback(run.error) if not run.ok else ""
        self.emit(
            {
                "type": "script",
                "n": n,
                "code": script,
                "ok": run.ok,
                "output": printed,
                "error": error[-1500:],
                "seconds": round(run.seconds, 3),
            }
        )
        self.state.scripts += 1
        if not run.ok:
            return f"Script failed:\n{error}" + (f"\nPrinted before the error:\n{printed}" if printed else "")
        return "Script output:\n" + (printed or "(nothing printed)")

    def _progress_note(self, attempt: Attempt, previous_best: tuple[int, int] | None, previous: Attempt | None) -> str:
        """Best so far, a regression, or a stall: what the model needs to steer the next reader."""
        st = self.state
        best = st.best
        if best is None or best.report is None:
            return ""
        note = f"Best so far: reader {best.n}, {best.report.matched} of {best.report.total} checks."
        if previous is not None and previous_best is not None and attempt.score < previous_best:
            note += (
                f" This reader is worse than reader {previous.n}. Start again from reader {previous.n}:\n"
                f"```python\n{previous.code}```"
            )
            return note
        if attempt.score > (previous_best or (-2, 0)):
            self.stall = 0
            return note
        self.stall += 1
        if self.stall >= 4:
            self.stall = 0
            self.need_think = True
            note += (
                " No progress in the last five readers. Step back: probe the bytes with decode views, and "
                "re-check the data type, byte order, start offset, record size and scale factor."
            )
        return note

    def _call(self, messages: list[dict[str, str]], n: int, phase: str) -> Completion:
        """One model turn, streamed to the browser, measured, and appended to the conversation."""
        st = self.state
        self.emit({"type": "turn", "n": n, "phase": phase})
        buf: list[str] = []
        last = [self.clock()]

        def on_text(piece: str) -> None:
            buf.append(piece)
            if self.clock() - last[0] > 0.08:
                self.emit({"type": "token", "n": n, "text": "".join(buf)})
                buf.clear()
                last[0] = self.clock()

        think = self.think_tokens if (self.need_think and phase == "decode") else 0
        self.need_think = False
        comp = self.llm.complete(self._compact(messages), on_text, think)
        if buf:
            self.emit({"type": "token", "n": n, "text": "".join(buf)})
        if phase == "decode":
            st.model_seconds += comp.seconds
            st.completion_tokens += comp.completion_tokens
            st.prompt_tokens += comp.prompt_tokens
            st.served_models[comp.model] = st.served_models.get(comp.model, 0) + 1
        self.emit({"type": "model", "n": n, "phase": phase, **comp.metrics()})
        messages.append({"role": "assistant", "content": comp.text})
        return comp

    def _ksy_phase(self, messages: list[dict[str, str]]) -> None:
        """After a verified reader: the same layout as a Kaitai Struct spec, compiled and checked."""
        st = self.state
        best = st.best
        if best is None or not best.run.ok:
            return
        messages.append({"role": "user", "content": KSY_PROMPT})
        for k in range(1, self.ksy_turns + 1):
            comp = self._call(messages, st.turns + k, "ksy")
            text = THINK.sub("", comp.text)
            found = [body for lang, body in KSY_BLOCK.findall(text) if lang or body.lstrip().startswith("meta:")]
            if not found:
                messages.append({"role": "user", "content": "Send the .ksy in a ```yaml block."})
                continue
            spec = found[-1].strip() + "\n"
            res = ksy.check_ksy(spec, self.path, best.run.coverage[0])
            preview = res.run.main.to_json(max_rows=4) if res.run is not None and res.run.ok else None
            self.emit(
                {
                    "type": "ksy",
                    "n": st.turns + k,
                    "k": k,
                    "ksy": spec,
                    "ok": res.ok,
                    "stage": res.stage,
                    "error": res.error[-1500:],
                    "agreement": round(res.agreement, 4),
                    "spans": res.spans[:400],
                    "preview": preview,
                }
            )
            if res.ok:
                st.ksy = spec
                return
            hint = {
                "compile": "The Kaitai compiler refused it:",
                "parse": "The compiled parser failed on the file:",
                "coverage": "It parses, but it misses bytes the reader reads:",
            }[res.stage]
            messages.append({"role": "user", "content": f"{hint}\n{res.error}\nSend the corrected .ksy."})

    def _attempt(self, code: str, turn: int) -> Attempt:
        st = self.state
        k = self.counter.next() if self.counter is not None else len(st.attempts) + 1
        copied = copied_values(code, self.checks)
        if copied:
            run = RunResult(ok=False, error="check values written into the code")
            att = Attempt(k, turn, code, run, None, copied)
        else:
            run = run_reader(code, [self.path, *self.extra_files])
            report = compare(self.visible, run.main) if run.ok else None
            if run.ok and report is not None:
                for extra, out, err in zip(self.extra_files, run.outputs[1:], run.errors[1:], strict=False):
                    if out is None:
                        report.issues.append(f"the reader fails on the user's other file {extra.name}: {err[-300:]}")
                    elif out.is_empty():
                        report.issues.append(f"the reader returns nothing for the user's other file {extra.name}")
            att = Attempt(k, turn, code, run, report, [])
            if report is not None and report.verified and self.held:
                att.held_ok = compare(self.held, run.main).verified
        st.attempts.append(att)
        if att.run.ok and att.report is not None and (st.best is None or att.score >= st.best.score):
            st.best = att
        if att.report is not None and att.report.verified and (not self.held or att.held_ok):
            st.verified = True
            st.verified_at = self.clock()
            st.best = att
            if self.stop is not None:
                self.stop.set()
        self.emit(self._attempt_event(att))
        return att

    def _attempt_event(self, att: Attempt) -> Event:
        r = att.run
        ev: Event = {
            "type": "attempt",
            "n": att.turn,
            "k": att.n,
            "code": att.code,
            "ok": r.ok,
            "seconds": round(r.seconds, 3),
            "copied": att.copied,
            "held": {"count": len(self.held), "ok": att.held_ok},
        }
        if r.ok and att.report is not None:
            out: ReaderOutput = r.main
            ev["report"] = att.report.to_json()
            ev["coverage"] = [list(x) for x in r.coverage[0]]
            ev["spans"] = [list(s) for s in out.spans[:400]]
            ev["preview"] = out.to_json(max_rows=8)
        else:
            ev["error"] = _clean_traceback(r.error)[-2000:] if r.error else ""
        return ev

    def _compact(self, messages: list[dict[str, str]]) -> list[dict[str, str]]:
        """Past MAX_CONTEXT_CHARS, keep the opening, the best reader so far, and the last four messages."""
        total = sum(len(m["content"]) for m in messages)
        if total <= MAX_CONTEXT_CHARS or len(messages) <= 8:
            return messages
        best = self.state.best
        note = "Earlier turns were removed to save space."
        if best is not None and best.report is not None:
            note += (
                f"\nThe best reader so far (attempt {best.n}) matched {best.report.matched} of "
                f"{best.report.total} checks:\n```python\n{best.code}```\n{best.report.to_text()}"
            )
        return [
            messages[0],
            messages[1],
            {"role": "assistant", "content": "Understood."},
            {"role": "user", "content": note},
            *messages[-4:],
        ]
