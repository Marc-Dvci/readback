"""Find the axis and the scale together, from numbers the header stores.

A reader that decodes the right samples can still miss every point check: its time axis is wrong, so the user's x
values land on the wrong rows, and the y values cannot be compared to find the scale. Instrument formats usually
store the axis as a start and an end (or a start and a step) in some unit, next to each other in the header. This
module tries every such pair, in the usual units, and keeps the ones where the user's points land on rows whose
values are the user's y values times one factor (and an offset, with three points or more). Plain arithmetic, no
model; the result is a hint, and the reader must still read these numbers from the bytes.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass

import numpy as np

from . import bytescan
from .checks import Check, Printed
from .output import ReaderOutput

PAIR_TYPES: tuple[tuple[str, str], ...] = (
    ("i4be", ">i4"),
    ("i4le", "<i4"),
    ("f4be", ">f4"),
    ("f4le", "<f4"),
    ("f8be", ">f8"),
    ("f8le", "<f8"),
    ("u4be", ">u4"),
    ("u4le", "<u4"),
)
UNITS: tuple[tuple[str, float], ...] = (("", 1.0), (" / 60", 60.0), (" / 1000", 1000.0), (" / 60000", 60000.0))


@dataclass(frozen=True)
class AxisFit:
    table: str
    column: str
    how: str  # "start and end" or "start and step"
    kind: str
    offset: int
    unit: str
    start: float
    step: float
    scale: float
    shift: float
    points: int
    explained: bool = True

    def describe(self, rows: int, data: bytes) -> str:
        size = int(self.kind[1])
        second = "end" if self.how == "start and end" else "step"
        axis = (
            f"x = start + row x (end - start) / ({rows} - 1)"
            if self.how == "start and end"
            else "x = start + row x step"
        )
        text = (
            f"- The axis for {self.column!r} (table {self.table!r}): start and {second} stored as {self.kind} at "
            f"0x{self.offset:x} and 0x{self.offset + size:x}{self.unit}, so {axis}"
            f" (start {self.start:.8g}, step {self.step:.8g})."
        )
        if self.scale == 1 and self.shift == 0:
            return text + f" With it the user's points equal {self.column!r} as decoded."
        text += f" With it the user's y values = {self.column!r} x {self.scale:.8g}"
        if self.shift:
            text += f" + {self.shift:.8g}"
        if not self.explained:
            return text + (
                f". No stored number makes {self.scale:.8g}: if your reader already scales {self.column!r}, the "
                "scale it applies is off by that factor; read the raw values and find the scale the header stores."
            )
        ways = bytescan.explain_number(data, self.scale, rel=1e-5)
        return text + (f"; {ways[0]}." if ways else ".")


def _pairs(data: bytes, end: int = 0x4000) -> tuple[np.ndarray, np.ndarray, list[tuple[str, int]]]:
    """Every two neighbouring numbers of one type in the header, at even offsets, as (first, second, where)."""
    firsts: list[float] = []
    seconds: list[float] = []
    where: list[tuple[str, int]] = []
    blob = data[: min(len(data), end)]
    seen: set[tuple[float, float]] = set()
    for kind, code in PAIR_TYPES:
        dt = np.dtype(code)
        for s in range(0, dt.itemsize, 2):
            k = (len(blob) - s) // dt.itemsize
            if k < 2:
                continue
            with np.errstate(all="ignore"):
                vals = np.frombuffer(blob[s : s + k * dt.itemsize], dtype=dt).astype(np.float64)
            a, b = vals[:-1], vals[1:]
            ok = np.isfinite(a) & np.isfinite(b) & (b != 0) & (np.abs(a) < 1e9) & (np.abs(b) < 1e9)
            if dt.kind == "f":
                ok &= ((np.abs(a) > 1e-6) | (a == 0)) & (np.abs(b) > 1e-6)
            for i in np.flatnonzero(ok):
                key = (float(a[i]), float(b[i]))
                if key in seen:
                    continue
                seen.add(key)
                firsts.append(key[0])
                seconds.append(key[1])
                where.append((kind, s + int(i) * dt.itemsize))
    return np.array(firsts), np.array(seconds), where


def _point_checks(checks: list[Check]) -> list[tuple[Printed, Printed]]:
    out = []
    for c in checks:
        if c.kind == "point":
            out.append((Printed.parse(c.x), Printed.parse(c.y)))
    return out


def search(data: bytes, out: ReaderOutput, checks: list[Check], limit: int = 2) -> list[tuple[AxisFit, int]]:
    """Axis and scale pairs from the header under which the unmatched points fit a decoded column."""
    pts = _point_checks(checks)
    if len(pts) < 2:
        return []
    first, second, where = _pairs(data)
    if not len(first):
        return []
    x = np.array([p[0].value for p in pts])
    xt = np.array([p[0].tol for p in pts])
    y = np.array([p[1].value for p in pts])
    yt = np.array([p[1].tol for p in pts])
    candidates: list[tuple[AxisFit, int]] = []
    for t in out.tables:
        for col in t.numeric_columns():
            v = col.num
            n = len(v)
            if n < 16 or not np.isfinite(v).all():
                continue
            for unit, u in UNITS:
                for how in ("start and end", "start and step"):
                    start = first / u
                    if how == "start and end":
                        step = (second - first) / u / (n - 1)
                    else:
                        step = second / u
                    good = step > 0
                    rows = np.zeros((len(first), len(pts)), dtype=np.int64)
                    with np.errstate(all="ignore"):
                        for i in range(len(pts)):
                            r = np.rint((x[i] - start) / np.where(good, step, 1.0))
                            ok = good & (r >= 0) & (r < n)
                            r = np.where(ok, r, 0).astype(np.int64)
                            ok &= np.abs(start + r * step - x[i]) <= xt[i] + 1e-12
                            good = ok
                            rows[:, i] = r
                    idx = np.flatnonzero(good)
                    if not len(idx):
                        continue
                    # A printed x can sit within its precision of two rows (the step is finer than the print):
                    # try the neighbouring rows too, as the point matcher does.
                    base, st0, sp0 = rows[idx], start[idx], step[idx]
                    best: dict[int, tuple[float, float]] = {}
                    for shift in itertools.product((0, -1, 1), repeat=len(pts)):
                        rr = base + np.array(shift)
                        inside = np.all((rr >= 0) & (rr < n), axis=1)
                        rr = np.where(inside[:, None], rr, 0)
                        near = inside & np.all(np.abs(st0[:, None] + rr * sp0[:, None] - x) <= xt + 1e-12, axis=1)
                        if not near.any():
                            continue
                        scales, shifts, ok = _scale_fits(v[rr], y, yt)
                        for jj in np.flatnonzero(ok & near):
                            best.setdefault(int(jj), (float(scales[jj]), float(shifts[jj])))
                    for j, (sc, sh) in list(best.items())[:300]:
                        cand = int(idx[j])
                        kind, off = where[cand]
                        fit = AxisFit(
                            t.name,
                            col.name,
                            how,
                            kind,
                            off,
                            unit,
                            float(start[cand]),
                            float(step[cand]),
                            sc,
                            sh,
                            len(pts),
                        )
                        candidates.append((fit, n))
    explained: dict[float, bool] = {}
    fits: list[tuple[int, AxisFit, int]] = []
    for fit, n in candidates:
        if fit.scale == 1 and fit.shift == 0:
            known = True
        else:
            skey = round(fit.scale, 9)
            if skey not in explained and len(explained) < 40:
                explained[skey] = bool(bytescan.explain_number(data, fit.scale, rel=1e-5))
            known = explained.get(skey, False)
        fits.append(((0 if known else 2) + (0 if fit.shift == 0 else 1), fit, n))
    fits.sort(key=lambda f: (f[0], f[1].offset))
    if fits and fits[0][0] >= 2:
        # No stored number makes the factor. Among many pairs that is easy to find by chance, so only a single
        # candidate axis is offered (the column may already carry a wrong scale; the axis can still be right).
        axes = {(f.table, f.column, f.kind, f.offset, f.unit, f.how) for _, f, _ in fits}
        if len(axes) != 1:
            return []
        _, f, n = fits[0]
        return [(AxisFit(**{**f.__dict__, "explained": False}), n)]
    out_fits: list[tuple[AxisFit, int]] = []
    seen: set[tuple[str, str, int]] = set()
    for rank, f, n in fits:
        if rank >= 2:
            continue
        key = (f.table, f.column, f.offset)
        if key in seen:
            continue
        seen.add(key)
        out_fits.append((f, n))
        if len(out_fits) >= limit:
            break
    return out_fits


def _scale_fits(vv: np.ndarray, y: np.ndarray, yt: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per candidate (row of `vv`): the factor, the offset, and whether they map the decoded values to the user's.
    Tried in order: equal as decoded; one factor; a factor and an offset (three points or more)."""
    k = len(vv)
    scales = np.ones(k)
    shifts = np.zeros(k)
    with np.errstate(all="ignore"):
        ok = np.all(np.abs(vv - y) <= yt, axis=1)
        top = int(np.argmax(np.abs(y)))
        s = y[top] / vv[:, top]
        s_ok = ~ok & np.isfinite(s) & (s != 0) & np.all(np.abs(s[:, None] * vv - y) <= yt, axis=1)
        scales = np.where(s_ok, s, scales)
        ok |= s_ok
        if vv.shape[1] >= 3:
            a = (y[1] - y[0]) / (vv[:, 1] - vv[:, 0])
            b = y[0] - a * vv[:, 0]
            l_ok = ~ok & np.isfinite(a) & np.isfinite(b) & (a != 0)
            l_ok &= np.all(np.abs(a[:, None] * vv + b[:, None] - y) <= yt, axis=1)
            scales = np.where(l_ok, a, scales)
            shifts = np.where(l_ok, b, shifts)
            ok |= l_ok
    return scales, shifts, ok


def note(data: bytes, out: ReaderOutput, unmatched_points: list[Check]) -> str:
    fits = search(data, out, unmatched_points)
    if not fits:
        return ""
    lines = [f.describe(n, data) for f, n in fits]
    return "Axis and scale that the header stores and the user's points agree with (code, not a model):\n" + "\n".join(
        lines
    )
