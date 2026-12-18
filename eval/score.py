"""Score a reader against the reference reader's full output: every value, not only the user's checks.

The agent never sees these values. A reference series counts as reproduced when one decoded column (or the same
column name joined across tables, for per-sweep tables) has the same length and matches it value by value.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from app.output import ReaderOutput

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "cases"
AXES_NOT_IN_FILE = {"time_s", "sweep0_time_s"}  # computed from a known rate, not stored in the file


@dataclass
class SeriesScore:
    name: str
    values: int
    matched: int
    column: str = ""

    @property
    def fraction(self) -> float:
        return self.matched / self.values if self.values else 0.0


@dataclass
class FileScore:
    series: list[SeriesScore] = field(default_factory=list)

    @property
    def values(self) -> int:
        return sum(s.values for s in self.series)

    @property
    def matched(self) -> int:
        return sum(s.matched for s in self.series)

    @property
    def fraction(self) -> float:
        return self.matched / self.values if self.values else 0.0

    def to_json(self) -> dict[str, Any]:
        return {
            "values": self.values,
            "matched": self.matched,
            "fraction": round(self.fraction, 6),
            "series": [
                {"name": s.name, "values": s.values, "matched": s.matched, "column": s.column} for s in self.series
            ],
        }


def candidates(out: ReaderOutput) -> list[tuple[str, np.ndarray]]:
    cands: list[tuple[str, np.ndarray]] = []
    by_name: dict[str, list[np.ndarray]] = {}
    for t in out.tables:
        for c in t.numeric_columns():
            cands.append((f"{t.name}.{c.name}", c.num))
            by_name.setdefault(c.name, []).append(c.num)
    for name, parts in by_name.items():
        if len(parts) > 1:
            cands.append((f"*.{name} joined", np.concatenate(parts)))
    # Long tables: one row per sample with a small grouping column (a channel or lead number). Split each other
    # column by that group, keeping row order, so it compares with one reference series per channel.
    for t in out.tables:
        nums = t.numeric_columns()
        for g in nums:
            finite = g.num[np.isfinite(g.num)]
            if len(finite) != len(g.num) or not len(finite) or not np.all(finite == np.round(finite)):
                continue
            groups = np.unique(finite)
            if not 2 <= len(groups) <= 16:
                continue
            for c in nums:
                if c is g or len(c.num) != len(g.num):
                    continue
                for u in groups:
                    cands.append((f"{t.name}.{c.name} where {g.name}={u:g}", c.num[g.num == u]))
    return cands


def _count_at(col: np.ndarray, ref: np.ndarray, shift: int, rtol: float, atol: float, step: int = 1) -> int:
    """Values where col[i] equals ref[i + shift], over the rows the two share."""
    lo, hi = max(0, -shift), min(len(col), len(ref) - shift)
    if hi <= lo:
        return 0
    a, b = col[lo:hi:step], ref[lo + shift : hi + shift : step]
    with np.errstate(invalid="ignore"):
        return int(np.isclose(a, b, rtol=rtol, atol=atol, equal_nan=True).sum())


def _aligned_count(col: np.ndarray, ref: np.ndarray, rtol: float, atol: float) -> int:
    """Values of the reference reproduced in order, at the best shift: a reader that decodes one sweep of two, or
    starts a few rows early, is credited with the values it does reproduce and no others."""
    exact = _count_at(col, ref, 0, rtol, atol)
    if len(col) == len(ref) and exact >= 0.99 * len(ref):
        return exact
    shifts = set(range(-64, 65))
    for k in {0, 1, len(col) // 3, len(col) // 2}:
        if k < len(col) and np.isfinite(col[k]):
            with np.errstate(invalid="ignore"):
                hits = np.flatnonzero(np.isclose(ref, col[k], rtol=rtol, atol=atol))[:200]
            shifts.update(int(h) - k for h in hits)
    step = max(1, min(len(col), len(ref)) // 5000)
    rough = sorted(shifts, key=lambda sh: -_count_at(col, ref, sh, rtol, atol, step))[:3]
    return max([exact] + [_count_at(col, ref, sh, rtol, atol) for sh in rough])


def match_series(ref: np.ndarray, out: ReaderOutput, rtol: float = 1e-5) -> tuple[int, str]:
    ref = np.asarray(ref, dtype=float)
    scale = float(np.nanmax(np.abs(ref))) if len(ref) and np.isfinite(ref).any() else 1.0
    atol = 1e-6 * max(1.0, scale)
    best, where = 0, ""
    for name, col in candidates(out):
        if not len(col):
            continue
        n = _aligned_count(np.asarray(col, dtype=float), ref, rtol, atol)
        if n > best:
            best, where = n, name
        if best == len(ref):
            break
    return best, where


def load_reference(case_id: str) -> tuple[dict[str, Any], dict[str, np.ndarray], dict[str, np.ndarray]]:
    meta = json.loads((CASES / "reference" / f"{case_id}.json").read_text(encoding="utf-8"))
    with np.load(CASES / "reference" / f"{case_id}.npz", allow_pickle=False) as z:
        main = {k.split("/", 1)[1]: z[k] for k in z.files if k.startswith("main/")}
        sib = {k.split("/", 1)[1]: z[k] for k in z.files if k.startswith("sibling/")}
    return meta, main, sib


def score_file(series: dict[str, np.ndarray], out: ReaderOutput | None) -> FileScore:
    fs = FileScore()
    for name, ref in series.items():
        if name in AXES_NOT_IN_FILE:
            continue
        if out is None:
            fs.series.append(SeriesScore(name, len(ref), 0))
            continue
        n, where = match_series(ref, out)
        fs.series.append(SeriesScore(name, len(ref), n, where))
    return fs
