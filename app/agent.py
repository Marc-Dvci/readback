"""The decode loop: the model proposes a reader, the sandbox runs it, the checks judge it, and the model fixes it.

One model call is one turn. A turn may ask to look at bytes (a `probe` block), send a reader (a `python` block),
or both. The loop stops when a reader reproduces every check and passes the structure checks, or when the time
budget runs out. Nothing the model says is trusted: only the run of its code counts.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import bytescan, ksy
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

Each turn, think briefly, then send one or both of these blocks:

1. A probe, to look at the bytes (JSON):
```probe
{"hexdump": [[offset, length]], "find_number": ["820.383"], "find_text": ["DD-ALK6B"]}
```
find_number searches 16/32/64-bit integers and floats in both byte orders; find_text searches ASCII and UTF-16.

2. A complete reader:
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
- read(data) receives the whole file as bytes. Return "fields" (every header value you decode, as numbers or text) \
and "tables" (one row per sample or record; keep the axis, such as time or wavelength, in the same row as the \
value). "spans" (optional) marks byte ranges you understood.
- Use the Python standard library only (struct, math, datetime, re, zlib, ...). No files, no network, no imports \
outside the standard library.
- Every value must come from the bytes. Never write a value from the user's checks into the code: such a reader is \
refused.
- Give numbers in the units the user sees: apply the scale factors, offsets and units the file stores. Keep text as \
it is stored.
- Every python block runs at once on the file. You get back which checks matched and hints for the others. Always \
send the complete reader, not a patch.
- Send a first reader early, even a partial one, and improve it from the feedback.
"""

BLOCK = re.compile(r"```(python|py|probe|json)[^\n]*\n(.*?)```", re.DOTALL)
KSY_BLOCK = re.compile(r"```(?:yaml|yml|ksy)[^\n]*\n(.*?)```", re.DOTALL)
KSY_PROMPT = """The reader is verified: every check matched.

Now describe the same layout as a Kaitai Struct spec (.ksy), so the format can be read from any language. Send it \
in a ```yaml block. It is compiled with kaitai-struct-compiler 0.11 and run on the file.

- meta: id (snake_case) and endian.
- seq for consecutive fields from offset 0; instances with pos for values at fixed offsets.
- Text: type str with size and encoding, or a small user type for length-prefixed text.
- Arrays: repeat: eos, or repeat: expr with repeat-expr.
- Describe what is stored (raw values, counts, scale factors). Do not compute time axes or physical units.
- Cover every byte range your reader reads."""
MAX_CONTEXT_CHARS = 140_000
FEEDBACK_LIMIT = 9000


@dataclass
class Budget:
    seconds: float = 180.0
    max_turns: int = 40


@dataclass
class Attempt:
    n: int
    turn: int
    code: str
    run: RunResult
    report: Report | None
    copied: list[str]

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

    @property
    def seconds(self) -> float:
        return (self.finished or time.perf_counter()) - self.started


THINK = re.compile(r"<think>.*?(</think>|$)", re.DOTALL)


def parse_blocks(text: str) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    """Return (python blocks, probe requests, problems). Reasoning a model prints in <think> tags is skipped."""
    text = THINK.sub("", text)
    codes: list[str] = []
    probes: list[dict[str, Any]] = []
    problems: list[str] = []
    for lang, body in BLOCK.findall(text):
        if lang in ("python", "py"):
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
    return codes, probes, problems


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
    text = "\n\n".join(out) or "empty probe: use hexdump, find_number or find_text"
    return text[:limit]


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
    lines += ["", "Start: probe if you need to, or send a first reader."]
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


def feedback(attempt: Attempt, size: int, extra_names: list[str]) -> str:
    r = attempt.run
    head = f"Reader attempt {attempt.n}:"
    if attempt.copied:
        return (
            f"{head} refused. It writes these check values into the code: {', '.join(attempt.copied)}. "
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
        ksy_turns: int = 3,
    ) -> None:
        self.ksy_turns = ksy_turns
        self.path = path
        self.data = path.read_bytes()
        self.checks = checks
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
            }
        )
        located = locate_checks(self.data, self.checks)
        self.emit(
            {
                "type": "scan",
                "regions": bytescan.regions(self.data),
                "strings": [[h.offset, h.encoding, str(h.value)[:60]] for h in bytescan.strings(self.data, limit=80)],
                "located": located,
            }
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": first_message(self.path.name, self.data, self.checks, self.hints, located)},
        ]
        try:
            self._loop(messages)
        except LLMError as e:
            st.reason = f"model error: {e}"
            self.emit({"type": "error", "message": st.reason})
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
                "matched": best.report.matched if best and best.report else 0,
                "total": len(self.checks),
                "turns": st.turns,
                "attempts": len(st.attempts),
                "seconds": round(st.seconds, 2),
                "model_seconds": round(st.model_seconds, 2),
                "completion_tokens": st.completion_tokens,
                "prompt_tokens": st.prompt_tokens,
                "served_models": st.served_models,
            }
        )
        if st.verified and self.ksy_turns and ksy.available():
            started = self.clock()
            try:
                self._ksy_phase(messages)
            except LLMError as e:
                self.emit({"type": "error", "message": f"model error while writing the .ksy: {e}"})
            self.emit({"type": "ksy_done", "ok": st.ksy is not None, "seconds": round(self.clock() - started, 2)})
        return st

    def _time_left(self) -> float:
        return self.budget.seconds - (self.clock() - self.state.started)

    def _loop(self, messages: list[dict[str, str]]) -> None:
        st = self.state
        while st.turns < self.budget.max_turns and self._time_left() > 0:
            st.turns += 1
            n = st.turns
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
            codes, probes, problems = parse_blocks(comp.text)
            replies: list[str] = list(problems)
            for req in probes:
                result = run_probe(self.data, req)
                self.emit({"type": "probe", "n": n, "request": req, "result": result})
                replies.append("Probe result:\n" + result)
            if codes:
                attempt = self._attempt(codes[-1], n)
                replies.append(feedback(attempt, len(self.data), [p.name for p in self.extra_files]))
                if st.verified:
                    return
            if not codes and not probes:
                replies.append(
                    "No probe or python block found. Send a ```probe``` block or a complete ```python``` reader."
                )
            left = self._time_left()
            replies.append(f"Time left: {max(0.0, left):.0f} s.")
            messages.append({"role": "user", "content": "\n\n".join(replies)})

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

        comp = self.llm.complete(self._compact(messages), on_text)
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
            found = KSY_BLOCK.findall(text)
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
        k = len(st.attempts) + 1
        copied = copied_values(code, self.checks)
        if copied:
            run = RunResult(ok=False, error="check values written into the code")
            att = Attempt(k, turn, code, run, None, copied)
        else:
            run = run_reader(code, [self.path, *self.extra_files])
            report = compare(self.checks, run.main) if run.ok else None
            if run.ok and report is not None:
                for extra, out, err in zip(self.extra_files, run.outputs[1:], run.errors[1:], strict=False):
                    if out is None:
                        report.issues.append(f"the reader fails on the user's other file {extra.name}: {err[-300:]}")
                    elif out.is_empty():
                        report.issues.append(f"the reader returns nothing for the user's other file {extra.name}")
            att = Attempt(k, turn, code, run, report, [])
        st.attempts.append(att)
        if att.run.ok and att.report is not None and (st.best is None or att.score >= st.best.score):
            st.best = att
        if att.report is not None and att.report.verified:
            st.verified = True
            st.best = att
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
