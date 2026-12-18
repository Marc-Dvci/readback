"""What the user can still see, and the rules that decide whether a reader's output reproduces it.

This module decides every verdict. A model writes readers; it never judges them.

Each check is printed text, so its precision is known: "820.383" matches any decoded value within half a unit of
its last digit. Matching ignores names: the model can call a column anything, only the values count.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

import numpy as np

from .output import Column, ReaderOutput, Table

Kind = Literal["text", "number", "point", "row", "count"]
KINDS: tuple[str, ...] = ("text", "number", "point", "row", "count")
RELATIVE_SLACK = 2e-7  # float32 storage of a printed float64 value


@dataclass(frozen=True)
class Printed:
    """A number as printed: its value and the half-unit of its last digit."""

    text: str
    value: float
    tol: float

    @staticmethod
    def parse(text: str) -> Printed:
        clean = text.strip().replace(",", "").replace("\u2212", "-")
        try:
            d = Decimal(clean)
        except InvalidOperation as e:
            raise ValueError(f"not a number: {text!r}") from e
        if not d.is_finite():
            raise ValueError(f"not a finite number: {text!r}")
        exp = d.as_tuple().exponent
        decimals = -exp if isinstance(exp, int) and exp < 0 else 0
        value = float(d)
        tol = 0.5 * 10.0**-decimals + RELATIVE_SLACK * abs(value) + 1e-12
        return Printed(clean, value, tol)

    def matches(self, v: float) -> bool:
        return abs(v - self.value) <= self.tol


def is_number_text(text: str) -> bool:
    try:
        Printed.parse(text)
    except ValueError:
        return False
    return True


@dataclass(frozen=True)
class Check:
    kind: Kind
    note: str = ""
    value: str = ""
    x: str = ""
    y: str = ""
    values: tuple[str, ...] = ()

    @staticmethod
    def from_dict(d: dict[str, Any]) -> Check:
        kind = str(d.get("kind", ""))
        if kind not in KINDS:
            raise ValueError(f"unknown check kind {kind!r}; use one of {', '.join(KINDS)}")
        note = str(d.get("note", ""))[:200]
        if kind == "point":
            c = Check("point", note, x=str(d["x"]), y=str(d["y"]))
            Printed.parse(c.x)
            Printed.parse(c.y)
            return c
        if kind == "row":
            vals = tuple(str(v) for v in d.get("values", []) if str(v).strip())
            if len(vals) < 2:
                raise ValueError("a row check needs at least two values")
            return Check("row", note, values=vals)
        value = str(d.get("value", "")).strip()
        if not value:
            raise ValueError(f"a {kind} check needs a value")
        if kind in ("number", "count"):
            p = Printed.parse(value)
            if kind == "count" and (p.value < 0 or p.value != int(p.value)):
                raise ValueError("a count must be a whole number")
        return Check(kind, note, value=value)  # type: ignore[arg-type]

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"kind": self.kind, "note": self.note}
        if self.kind == "point":
            d.update(x=self.x, y=self.y)
        elif self.kind == "row":
            d["values"] = list(self.values)
        else:
            d["value"] = self.value
        return d

    def label(self) -> str:
        if self.kind == "point":
            return f"point ({self.x}, {self.y})"
        if self.kind == "row":
            return "row [" + ", ".join(self.values) + "]"
        return f"{self.kind} {self.value!r}"


@dataclass
class CheckResult:
    check: Check
    matched: bool
    where: str = ""
    hint: str = ""
    table: str = ""
    axis: str = ""
    ratios: dict[str, tuple[float, float]] = field(
        default_factory=dict
    )  # column -> (expected / decoded, expected - decoded)


@dataclass
class Report:
    results: list[CheckResult]
    issues: list[str] = field(default_factory=list)

    @property
    def matched(self) -> int:
        return sum(r.matched for r in self.results)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def verified(self) -> bool:
        return self.total > 0 and self.matched == self.total and not self.issues

    def score(self) -> tuple[int, int]:
        """Higher is better: checks matched, then fewer issues."""
        return (self.matched, -len(self.issues))

    def to_text(self) -> str:
        lines = [f"Checks matched: {self.matched} of {self.total}"]
        for r in self.results:
            mark = "MATCHED" if r.matched else "NOT MATCHED"
            line = f"- {mark}: {r.check.label()}"
            if r.check.note:
                line += f" ({r.check.note})"
            if r.where:
                line += f" -> {r.where}"
            lines.append(line)
            if r.hint:
                lines.append(f"    {r.hint}")
        lines.extend(self.ratio_notes())
        if self.issues:
            lines.append("Structure problems:")
            lines.extend(f"- {i}" for i in self.issues)
        return "\n".join(lines)

    def ratio_notes(self) -> list[str]:
        """When several points sit on the right axis rows, do their values differ from the decoded ones by one
        factor (a scale to apply), by one offset, or by neither (the column is the wrong data)?"""
        by_col: dict[str, list[tuple[float, float]]] = {}
        for r in self.results:
            for col, pair in r.ratios.items():
                by_col.setdefault(col, []).append(pair)
        notes = []
        for col, pairs in by_col.items():
            if len(pairs) < 2:
                continue
            ratios = np.array([p[0] for p in pairs])
            diffs = np.array([p[1] for p in pairs])
            name = col.split(".", 1)[1]
            if np.all(np.abs(ratios / ratios[0] - 1) < 0.005):
                notes.append(
                    f"Every point differs from column {name!r} by the same factor, {ratios[0]:.8g}: the "
                    "values need that scale (often stored in the header; find_number it)."
                )
            elif np.all(np.abs(diffs - diffs[0]) <= 1e-6 * max(1.0, float(np.abs(diffs).max())) + 1e-9):
                notes.append(f"Every point differs from column {name!r} by the same offset, {diffs[0]:.8g}.")
            else:
                shown = ", ".join(f"{r:.4g}" for r in ratios)
                notes.append(
                    f"Points disagree on the factor to column {name!r} ({shown}): that column is not a "
                    "scaled copy of the values. Check the sample type, the start offset and the record size."
                )
        return notes

    def to_json(self) -> dict[str, Any]:
        return {
            "matched": self.matched,
            "total": self.total,
            "verified": self.verified,
            "results": [
                {"check": r.check.to_dict(), "matched": r.matched, "where": r.where, "hint": r.hint}
                for r in self.results
            ],
            "issues": list(self.issues),
        }


# --- normalisation -------------------------------------------------------------------------------------------------

_SPACES = re.compile(r"\s+")
_NUMBER_IN_TEXT = re.compile(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
DATE_FORMATS = (
    "%d-%b-%y, %H:%M:%S",
    "%d-%b-%y %H:%M:%S",
    "%d %b %y %I:%M %p",
    "%d %b %y  %I:%M %p",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%d.%m.%Y",
    "%d-%b-%Y",
    "%d %b %Y",
    "%Y/%m/%d %H:%M:%S",
    "%d-%b-%y",
)


def norm(text: str) -> str:
    return _SPACES.sub(" ", text.replace("\x00", " ")).strip().casefold()


def parse_date(text: str) -> datetime | None:
    t = _SPACES.sub(" ", text.strip())
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(t, fmt.replace("  ", " "))
        except ValueError:
            continue
    return None


# --- matchers ------------------------------------------------------------------------------------------------------


def _match_text(check: Check, out: ReaderOutput) -> CheckResult:
    want = norm(check.value)
    for k, v in out.fields.items():
        if isinstance(v, str) and want in norm(v):
            return CheckResult(check, True, f"field {k!r}")
    for t in out.tables:
        for c in t.columns:
            if want in norm(c.name):
                return CheckResult(check, True, f"column name in table {t.name!r}")
            if not c.numeric:
                for i, s in enumerate(c.text):
                    if want in norm(s):
                        return CheckResult(check, True, f"table {t.name!r}, column {c.name!r}, row {i}")
    wanted_date = parse_date(check.value)
    if wanted_date is not None:
        for k, v in out.fields.items():
            if isinstance(v, str) and parse_date(v) == wanted_date:
                return CheckResult(check, True, f"field {k!r} (same date and time)")
    hint = "no decoded text contains it"
    strings = [s for s in out.strings() if s]
    if strings:
        hint += "; decoded text includes " + ", ".join(repr(s[:40]) for s in strings[:6])
    return CheckResult(check, False, hint=hint)


def _numbers_in_fields(out: ReaderOutput) -> list[tuple[str, float]]:
    nums: list[tuple[str, float]] = []
    for k, v in out.fields.items():
        if isinstance(v, bool) or v is None:
            continue
        if isinstance(v, (int, float)):
            nums.append((k, float(v)))
        elif isinstance(v, str):
            nums.extend((k, float(m)) for m in _NUMBER_IN_TEXT.findall(v))
    return nums


def _match_number(check: Check, out: ReaderOutput) -> CheckResult:
    p = Printed.parse(check.value)
    nums = _numbers_in_fields(out)
    for k, v in nums:
        if p.matches(v):
            return CheckResult(check, True, f"field {k!r} = {v:.10g}")
    if nums:
        closest = min(nums, key=lambda kv: abs(kv[1] - p.value))
        ratio = f"; ratio {p.value / closest[1]:.6g}" if closest[1] else ""
        return CheckResult(
            check, False, hint=f"closest decoded number: field {closest[0]!r} = {closest[1]:.10g}{ratio}"
        )
    return CheckResult(check, False, hint="the output has no numeric fields")


def _close(col: Column, p: Printed) -> np.ndarray:
    with np.errstate(invalid="ignore"):
        return np.abs(col.num - p.value) <= p.tol


def _axis_columns(t: Table) -> list[Column]:
    """Columns that rise or fall steadily, the ones that can carry x."""
    return [
        c
        for c in t.numeric_columns()
        if len(c.num) >= 3
        and np.ptp(c.num[np.isfinite(c.num)] if np.isfinite(c.num).any() else [0]) > 0
        and _axis_ok(c)
    ]


def _match_point(check: Check, out: ReaderOutput) -> CheckResult:
    px, py = Printed.parse(check.x), Printed.parse(check.y)
    # A match may use any pair of columns; the structure checks then require the x column to be an axis.
    for t in out.tables:
        cols = t.numeric_columns()
        for cx in cols:
            rows = np.flatnonzero(_close(cx, px))
            if not len(rows):
                continue
            for cy in cols:
                if cy is cx:
                    continue
                n = min(len(cy), len(cx))
                r = rows[rows < n]
                hit = r[np.abs(cy.num[r] - py.value) <= py.tol]
                if len(hit):
                    i = int(hit[0])
                    where = f"table {t.name!r}, row {i}: {cx.name}={cx.num[i]:.8g}, {cy.name}={cy.num[i]:.8g}"
                    return CheckResult(check, True, where, table=t.name, axis=cx.name)
    hint, ratios = _point_hint(check, px, py, out)
    return CheckResult(check, False, hint=hint, ratios=ratios)


def _point_hint(
    check: Check, px: Printed, py: Printed, out: ReaderOutput
) -> tuple[str, dict[str, tuple[float, float]]]:
    """Why a point did not match, looking first at the columns that can be an axis."""
    axes = [(t, c) for t in out.tables for c in _axis_columns(t)]
    for t, cx in axes:
        rows = np.flatnonzero(_close(cx, px))
        if not len(rows):
            continue
        i = int(rows[0])
        others = [c for c in t.numeric_columns() if c is not cx and i < len(c)]
        vals = ", ".join(f"{c.name}={c.num[i]:.8g}" for c in others[:6]) or "no other numbers"
        ratios = {f"{t.name}.{c.name}": (py.value / c.num[i], py.value - c.num[i]) for c in others[:3] if c.num[i]}
        shown = [f"{k.split('.', 1)[1]}: {r:.6g}" for k, (r, _) in ratios.items()]
        hint = (
            f"x={check.x} is in axis column {cx.name!r} (table {t.name!r}, row {i}); that row has {vals}; "
            f"expected y={check.y}" + (f". Expected / decoded: {', '.join(shown)}" if shown else "")
        )
        shift = _nearby_row(others, i, py)
        if shift:
            hint += f". y={check.y} is {shift}: shift the axis by that many steps (check its start)"
        return hint, ratios
    return _point_hint_no_x(check, px, py, out, axes), {}


def _nearby_row(cols: list[Column], i: int, py: Printed, reach: int = 8) -> str:
    """Is the expected y a few rows away from the row the axis picks? Then the axis is shifted."""
    for k in sorted(range(-reach, reach + 1), key=abs):
        j = i + k
        if k == 0 or j < 0:
            continue
        for c in cols:
            if j < len(c.num) and abs(c.num[j] - py.value) <= py.tol:
                return f"in column {c.name!r} {abs(k)} row{'s' if abs(k) > 1 else ''} {'later' if k > 0 else 'earlier'}"
    return ""


def _point_hint_no_x(
    check: Check, px: Printed, py: Printed, out: ReaderOutput, axes: list[tuple[Table, Column]]
) -> str:
    for t in out.tables:
        for cy in t.numeric_columns():
            rows = np.flatnonzero(_close(cy, py))
            if not len(rows):
                continue
            i = int(rows[0])
            xs = [f"{c.name}={c.num[i]:.8g}" for c in _axis_columns(t) if c is not cy and i < len(c)]
            if not xs:
                continue
            first = next(c for c in _axis_columns(t) if c is not cy)
            ratio = first.num[i] / px.value if px.value else 0.0
            return (
                f"y={check.y} is in column {cy.name!r} (table {t.name!r}, row {i}), where the axis says "
                f"{', '.join(xs)} instead of x={check.x}"
                + (f" (decoded / expected = {ratio:.6g}: check the axis start, step and units)" if ratio else "")
            )
    if not axes:
        if not any(t.numeric_columns() for t in out.tables):
            return "no decoded table has numeric columns"
        return (
            "no column rises or falls steadily, so there is no axis for x: put the axis (time, wavelength, or "
            "index times step) in its own column, in the same rows as the values"
        )
    t, cx = axes[0]
    finite = cx.num[np.isfinite(cx.num)]
    lo, hi = float(np.min(finite)), float(np.max(finite))
    if lo <= px.value <= hi:
        j = int(np.argmin(np.abs(cx.num - px.value)))
        step = float(np.median(np.abs(np.diff(finite)))) if len(finite) > 1 else 0.0
        return (
            f"no row of the axis column {cx.name!r} (table {t.name!r}) is within the printed precision of "
            f"x={check.x}: the nearest is row {j} = {cx.num[j]:.8g}, and the step is {step:.6g} over {len(finite)} "
            "rows. The step or the number of samples is probably wrong."
        )
    return (
        f"x={check.x} is outside the axis column {cx.name!r} (table {t.name!r}), which runs from "
        f"{finite[0]:.8g} to {finite[-1]:.8g} over {len(finite)} rows (check the axis start, step and units)"
    )


def _cell_mask(col: Column, value: str) -> np.ndarray:
    if col.numeric:
        if is_number_text(value):
            return _close(col, Printed.parse(value))
        return np.zeros(len(col), dtype=bool)
    want = norm(value)
    return np.fromiter((norm(s) == want for s in col.text), dtype=bool, count=len(col.text))


def _match_row(check: Check, out: ReaderOutput) -> CheckResult:
    best: tuple[int, str] = (0, "")
    for t in out.tables:
        n = t.rows
        if not n:
            continue
        row_ok = np.ones(n, dtype=bool)
        found = 0
        for v in check.values:
            m = np.zeros(n, dtype=bool)
            for c in t.columns:
                cm = _cell_mask(c, v)
                m[: len(cm)] |= cm
            if m.any():
                found += 1
            row_ok &= m
        if row_ok.any():
            return CheckResult(check, True, f"table {t.name!r}, row {int(np.flatnonzero(row_ok)[0])}")
        if found > best[0]:
            best = (found, f"table {t.name!r} holds {found} of {len(check.values)} values, never all in one row")
    return CheckResult(check, False, hint=best[1] or "none of the values appear in any decoded table")


def _match_count(check: Check, out: ReaderOutput) -> CheckResult:
    want = int(Printed.parse(check.value).value)
    for t in out.tables:
        if t.rows == want:
            return CheckResult(check, True, f"table {t.name!r} has {want} rows")
    sizes = ", ".join(f"{t.name!r}: {t.rows}" for t in out.tables) or "no tables"
    return CheckResult(check, False, hint=f"table sizes: {sizes}")


MATCHERS = {
    "text": _match_text,
    "number": _match_number,
    "point": _match_point,
    "row": _match_row,
    "count": _match_count,
}


def match(check: Check, out: ReaderOutput) -> CheckResult:
    return MATCHERS[check.kind](check, out)


# --- structure checks ----------------------------------------------------------------------------------------------


def _axis_ok(col: Column) -> bool:
    """An axis rises or falls steadily; restarts are allowed (one axis per sweep)."""
    v = col.num[np.isfinite(col.num)]
    if len(v) < 3:
        return True
    d = np.diff(v)
    d = d[d != 0]
    if not len(d):
        return False
    sign = np.sign(np.median(d))
    return bool(np.mean(np.sign(d) == sign) >= 0.9)


def structure_issues(out: ReaderOutput, results: list[CheckResult]) -> list[str]:
    issues = []
    if out.is_empty():
        return ["the reader returned no fields and no table rows"]
    used: dict[tuple[str, str], Column] = {}
    for r in results:
        if r.matched and r.check.kind == "point":
            table = table_by_name(out, r.table)
            col = next((c for c in table.columns if c.name == r.axis and c.numeric), None) if table else None
            if col is not None:
                used[(r.table, r.axis)] = col
    for (tname, cname), col in used.items():
        if not _axis_ok(col):
            issues.append(f"column {cname!r} in table {tname!r} is used as an axis but does not rise or fall steadily")
    for t in out.tables:
        for c in t.numeric_columns():
            n = len(c.num)
            if n and (bad := int((~np.isfinite(c.num)).sum())) > max(1, n // 100):
                issues.append(
                    f"column {c.name!r} in table {t.name!r} has {bad} of {n} values that are not finite numbers"
                )
    return issues


def compare(checks: list[Check], out: ReaderOutput) -> Report:
    results = [match(c, out) for c in checks]
    return Report(results, structure_issues(out, results))


# --- values copied into the code ----------------------------------------------------------------------------------

COMMON_CONSTANTS = frozenset(
    {
        0,
        1,
        2,
        3,
        4,
        5,
        6,
        7,
        8,
        10,
        12,
        16,
        24,
        32,
        60,
        64,
        100,
        128,
        255,
        256,
        512,
        1000,
        1024,
        2048,
        3600,
        4096,
        32767,
        32768,
        65535,
        65536,
    }
)


def _distinctive(p: Printed) -> bool:
    if p.value in COMMON_CONSTANTS:
        return False
    digits = len(p.text.replace("-", "").replace(".", "").lstrip("0"))
    return digits >= 3


def copied_values(code: str, checks: list[Check]) -> list[str]:
    """Check values that appear as literals in the reader's code: a reader must find them in the bytes."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    numbers: list[float] = []
    texts: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                numbers.append(float(node.value))
            elif isinstance(node.value, str):
                texts.append(norm(node.value))
    found: list[str] = []
    for c in checks:
        printed: list[str] = []
        words: list[str] = []
        if c.kind == "point":
            printed = [c.x, c.y]
        elif c.kind in ("number", "count"):
            printed = [c.value]
        elif c.kind == "text":
            words = [c.value]
        else:
            for v in c.values:
                (printed if is_number_text(v) else words).append(v)
        for t in printed:
            p = Printed.parse(t)
            if _distinctive(p) and any(p.matches(n) for n in numbers):
                found.append(t)
        for w in words:
            nw = norm(w)
            if len(nw) >= 4 and any(nw in s for s in texts):
                found.append(w)
    found.extend(opaque_constants(tree))
    return found


_HEX_BLOB = re.compile(r"(?:[0-9a-fA-F]{2}[\s:]?){12,}")
_B64_BLOB = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")
OPAQUE_BYTES = 12


def opaque_constants(tree: ast.AST) -> list[str]:
    """Long byte, hex or base64 constants: a reader has no need for them, and they can carry the user's values in
    disguise (for example an XOR key that turns any bytes into the expected text)."""
    found: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant):
            continue
        v = node.value
        if isinstance(v, bytes) and len(v) >= OPAQUE_BYTES and not _plain_magic(v):
            found.append(f"a {len(v)}-byte constant")
        elif isinstance(v, str) and (_HEX_BLOB.fullmatch(v.strip()) or _B64_BLOB.fullmatch(v.strip())):
            found.append(f"an encoded constant of {len(v.strip())} characters")
    return found


def _plain_magic(v: bytes) -> bool:
    """Readable signatures such as b"GC DATA FILE" are allowed: they name a format, they carry no values."""
    return all(32 <= b < 127 for b in v)


def summarize_table_shapes(out: ReaderOutput) -> list[tuple[str, int, tuple[str, ...]]]:
    return [(t.name, t.rows, tuple(c.name for c in t.columns)) for t in out.tables]


def table_by_name(out: ReaderOutput, name: str) -> Table | None:
    return next((t for t in out.tables if t.name == name), None)
