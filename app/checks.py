"""What the user can still see, and the rules that decide whether a reader's output reproduces it.

This module decides every verdict. A model writes readers; it never judges them.

Each check is printed text, so its precision is known: "820.383" matches any decoded value within half a unit of
its last digit. Matching ignores names: the model can call a column anything, only the values count.
"""

from __future__ import annotations

import ast
import math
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
    decoded: dict[str, float] = field(default_factory=dict)  # column -> decoded value on the row x points to
    y_row: tuple[str, int] | None = None  # (table, row) when y sits on exactly one row and x does not match there
    value: str = ""  # for a matched point: the column that holds y


@dataclass(frozen=True)
class Finding:
    kind: str  # scale, offset, linear, disagree, axis
    column: str
    a: float
    b: float
    text: str
    points: int
    rel: float = 1e-4  # how far the solved numbers may be from the stored ones, relative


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
        return [f.text for f in self.findings()]

    def findings(self) -> list[Finding]:
        """What plain arithmetic says about the failed points: the values are the decoded column times a factor, plus
        an offset, or a line in it; or the axis is a line in the row number. Code solves these; the model then has
        to find where the file stores the numbers."""
        found: list[Finding] = []
        by_col: dict[str, list[tuple[float, float, float]]] = {}
        for r in self.results:
            if r.matched or r.check.kind != "point":
                continue
            p = Printed.parse(r.check.y)
            for col, val in r.decoded.items():
                by_col.setdefault(col, []).append((val, p.value, p.tol))
        for col, pts in by_col.items():
            if len(pts) < 2:
                continue
            name = col.split(".", 1)[1]
            v = np.array([q[0] for q in pts])
            y = np.array([q[1] for q in pts])
            tol = np.array([q[2] for q in pts])
            ratios = np.divide(y, v, out=np.full_like(y, np.nan), where=v != 0)
            med = float(np.median(ratios)) if np.isfinite(ratios).all() else 0.0
            agree = np.abs(ratios / med - 1) < 0.005 if med else np.zeros(len(ratios), dtype=bool)
            if med and agree.sum() >= max(2, len(pts) - 1):
                # The factor lies in every agreeing point's interval [(y - tol) / v, (y + tol) / v].
                lo = np.minimum((y - tol) / v, (y + tol) / v)[agree].max()
                hi = np.maximum((y - tol) / v, (y + tol) / v)[agree].min()
                k = float((lo + hi) / 2) if lo <= hi else med
                spread = float((ratios[agree].max() - ratios[agree].min()) / abs(med))
                rel = float(abs(hi - lo) / 2 / abs(k)) if lo <= hi else max(1e-4, spread)
                found.append(
                    Finding(
                        "scale",
                        name,
                        k,
                        0.0,
                        (
                            f"Every point differs from column {name!r} by the same factor, {k:.8g}: the values need that "
                            "scale (often stored in the header)."
                        ),
                        len(pts),
                        max(2e-6, rel),
                    )
                )
                continue
            diffs = y - v
            if np.all(np.abs(diffs - diffs[0]) <= 2 * tol + 1e-9):
                d = float(np.median(diffs))
                found.append(
                    Finding(
                        "offset",
                        name,
                        1.0,
                        d,
                        f"Every point differs from column {name!r} by the same offset, {d:.8g}.",
                        len(pts),
                    )
                )
                continue
            if len(set(v.tolist())) >= 2:
                a_, b_ = np.polyfit(v, y, 1)
                resid = np.abs(y - (a_ * v + b_))
                if np.all(resid <= 3 * tol + 1e-9):
                    sure = "" if len(pts) >= 3 else " (two points: a third point would confirm it)"
                    found.append(
                        Finding(
                            "linear",
                            name,
                            float(a_),
                            float(b_),
                            (
                                f"The values are a line in column {name!r}: value = {a_:.10g} x {name} + {b_:.10g}{sure}. "
                                "Find the scale and the offset the header stores."
                            ),
                            len(pts),
                        )
                    )
                    continue
            shown = ", ".join(f"{r:.4g}" for r in ratios)
            found.append(
                Finding(
                    "disagree",
                    name,
                    0.0,
                    0.0,
                    (
                        f"Points disagree on the factor to column {name!r} ({shown}) and fit no line in it: that column is not "
                        "the values. Check the sample type, the start offset and the record size."
                    ),
                    len(pts),
                )
            )
        rows: dict[str, list[tuple[int, float, float]]] = {}
        for r in self.results:
            if not r.matched and r.y_row is not None:
                px = Printed.parse(r.check.x)
                rows.setdefault(r.y_row[0], []).append((r.y_row[1], px.value, px.tol))
        for table, axis_pts in rows.items():
            if len(axis_pts) < 2 or len({q[0] for q in axis_pts}) < 2:
                continue
            idx = np.array([q[0] for q in axis_pts], dtype=float)
            x = np.array([q[1] for q in axis_pts])
            xtol = np.array([q[2] for q in axis_pts])
            a_, b_ = np.polyfit(idx, x, 1)
            if a_ != 0 and np.all(np.abs(x - (a_ * idx + b_)) <= 3 * xtol + 1e-9):
                sure = "" if len(axis_pts) >= 3 else " (from two points)"
                found.append(
                    Finding(
                        "axis",
                        table,
                        float(a_),
                        float(b_),
                        (
                            f"Where the user's y values sit in table {table!r}, their x values fit x = {a_:.10g} x row + "
                            f"{b_:.10g}{sure}: the axis starts at {b_:.8g} and steps by {a_:.8g} per row."
                        ),
                        len(axis_pts),
                    )
                )
        return found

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
                    return CheckResult(check, True, where, table=t.name, axis=cx.name, value=cy.name)
    hint, ratios, decoded, y_row = _point_hint(check, px, py, out)
    return CheckResult(check, False, hint=hint, ratios=ratios, decoded=decoded, y_row=y_row)


def _point_hint(
    check: Check, px: Printed, py: Printed, out: ReaderOutput
) -> tuple[str, dict[str, tuple[float, float]], dict[str, float], tuple[str, int] | None]:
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
        decoded = {f"{t.name}.{c.name}": float(c.num[i]) for c in others[:3] if np.isfinite(c.num[i])}
        shown = [f"{k.split('.', 1)[1]}: {r:.6g}" for k, (r, _) in ratios.items()]
        hint = (
            f"x={check.x} is in axis column {cx.name!r} (table {t.name!r}, row {i}); that row has {vals}; "
            f"expected y={check.y}" + (f". Expected / decoded: {', '.join(shown)}" if shown else "")
        )
        shift = _nearby_row(others, i, py)
        if shift:
            hint += f". y={check.y} is {shift}: shift the axis by that many steps (check its start)"
        return hint, ratios, decoded, None
    hint, y_row = _point_hint_no_x(check, px, py, out, axes)
    return hint, {}, {}, y_row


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


def _unique_y_row(out: ReaderOutput, py: Printed) -> tuple[Table, Column, int] | None:
    """The one row where y appears, in the first column where it appears exactly once."""
    for t in out.tables:
        for cy in t.numeric_columns():
            rows = np.flatnonzero(_close(cy, py))
            if len(rows) == 1:
                return t, cy, int(rows[0])
    return None


def _point_hint_no_x(
    check: Check, px: Printed, py: Printed, out: ReaderOutput, axes: list[tuple[Table, Column]]
) -> tuple[str, tuple[str, int] | None]:
    unique = _unique_y_row(out, py)
    y_row = (unique[0].name, unique[2]) if unique else None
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
                + (f" (decoded / expected = {ratio:.6g}: check the axis start, step and units)" if ratio else ""),
                y_row,
            )
    if not axes:
        if not any(t.numeric_columns() for t in out.tables):
            return "no decoded table has numeric columns", y_row
        where = f" (y={check.y} is in column {unique[1].name!r}, row {unique[2]})" if unique else ""
        return (
            "no column rises or falls steadily, so there is no axis for x: put the axis (time, wavelength, or "
            f"index times step) in its own column, in the same rows as the values{where}",
            y_row,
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
            "rows. The step or the number of samples is probably wrong.",
            y_row,
        )
    return (
        f"x={check.x} is outside the axis column {cx.name!r} (table {t.name!r}), which runs from "
        f"{finite[0]:.8g} to {finite[-1]:.8g} over {len(finite)} rows (check the axis start, step and units)",
        y_row,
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


ORDINAL = {2: "second", 3: "third", 4: "fourth"}


def _roughness(v: np.ndarray, lag: int) -> float:
    return float(np.mean(np.abs(v[lag:] - v[:-lag])))


def interleaved_stride(col: Column, table: Table) -> int:
    """2 to 4 when every k-th row of a column makes a much smoother series than its neighbouring rows: k channels
    stored row after row in one column. 0 otherwise, and 0 when a column of the table names the channel of each row
    (a long table, which is a fine way to store channels)."""
    v = col.num[np.isfinite(col.num)][:200_000]
    if len(v) < 64 or len(np.unique(v)) <= 16:  # too short, or a column of labels such as a channel number
        return 0
    r1 = _roughness(v, 1)
    if r1 == 0:
        return 0
    for k in (2, 3, 4):
        if _roughness(v, k) < 0.4 * r1 and all(_roughness(v, j) > 0.6 * r1 for j in range(2, k)):
            for g in table.numeric_columns():
                if g is col or len(g.num) != len(col.num):
                    continue
                gv = g.num[: len(v)]
                if np.mean(gv[k:] == gv[:-k]) > 0.99 and np.mean(gv[1:] != gv[:-1]) > 0.5:
                    return 0
            return k
    return 0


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
    seen: set[tuple[str, str]] = set()
    for r in results:
        if not (r.matched and r.check.kind == "point" and r.value) or (r.table, r.value) in seen:
            continue
        seen.add((r.table, r.value))
        table = table_by_name(out, r.table)
        col = next((c for c in table.columns if c.name == r.value and c.numeric), None) if table else None
        if table is not None and col is not None and (k := interleaved_stride(col, table)):
            issues.append(
                f"column {r.value!r} in table {r.table!r} looks like {k} channels stored row after row: every "
                f"{ORDINAL[k]} row makes a smooth series, neighbouring rows do not. Give each channel its own column, "
                "with its own axis"
            )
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
    found.extend(fitted_constants(tree))
    return found


KNOWN_CONSTANTS = (
    273.15,
    9.80665,
    0.45359237,
    3.141592653589793,
    2.718281828459045,
    0.017453292519943295,
    57.29577951308232,
    25.4,
    2.54,
)
FITTED_DIGITS = 5


def fitted_constants(tree: ast.AST) -> list[str]:
    """Decimal numbers with five or more significant digits. A reader reads its scales, starts and steps from the
    file; a number like 1640.08 or 0.023631 in its code was chosen to make the shown values match."""
    found: list[str] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, float)):
            continue
        v = node.value
        if not math.isfinite(v) or any(abs(v - k) <= 1e-12 * abs(k) for k in KNOWN_CONSTANTS):
            continue
        digits = len(Decimal(repr(v)).normalize().as_tuple().digits)
        if digits >= FITTED_DIGITS:
            found.append(f"a fitted number {v!r}")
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
