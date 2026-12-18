"""What a reader returns, after the sandbox has normalised it: scalar fields and column tables."""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field
from typing import Any

import numpy as np

Scalar = str | int | float | bool | None


@dataclass
class Column:
    name: str
    numeric: bool
    num: np.ndarray = field(default_factory=lambda: np.zeros(0))
    text: list[str] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.num) if self.numeric else len(self.text)


@dataclass
class Table:
    name: str
    columns: list[Column]

    @property
    def rows(self) -> int:
        return max((len(c) for c in self.columns), default=0)

    def numeric_columns(self) -> list[Column]:
        return [c for c in self.columns if c.numeric]


@dataclass
class ReaderOutput:
    fields: dict[str, Scalar] = field(default_factory=dict)
    tables: list[Table] = field(default_factory=list)
    spans: list[tuple[int, int, str]] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not self.fields and not any(t.rows for t in self.tables)

    def strings(self) -> list[str]:
        """Every text value: string fields, column names and string cells."""
        out = [v for v in self.fields.values() if isinstance(v, str)]
        for t in self.tables:
            for c in t.columns:
                out.append(c.name)
                if not c.numeric:
                    out.extend(c.text)
        return out

    def describe(self, rows: int = 3, max_fields: int = 40) -> str:
        """A short text view of the output, for the agent and the log."""
        lines = []
        if self.fields:
            lines.append(f"fields ({len(self.fields)}):")
            for k, v in list(self.fields.items())[:max_fields]:
                lines.append(f"  {k} = {v!r}"[:160])
            if len(self.fields) > max_fields:
                lines.append(f"  ... {len(self.fields) - max_fields} more")
        for t in self.tables:
            cols = ", ".join(f"{c.name}{'' if c.numeric else ' (text)'}" for c in t.columns[:12])
            more = f", ... {len(t.columns) - 12} more" if len(t.columns) > 12 else ""
            lines.append(f"table {t.name!r}: {t.rows} rows; columns: {cols}{more}")
            for i in list(range(min(rows, t.rows))) + ([t.rows - 1] if t.rows > rows else []):
                cells = []
                for c in t.columns[:8]:
                    if i < len(c):
                        cells.append(f"{c.num[i]:.6g}" if c.numeric else repr(c.text[i])[:24])
                lines.append(f"  row {i}: " + ", ".join(cells))
        return "\n".join(lines) if lines else "(empty output)"

    def to_json(self, max_rows: int | None = None) -> dict[str, Any]:
        tables = []
        for t in self.tables:
            n = t.rows if max_rows is None else min(t.rows, max_rows)
            tables.append(
                {
                    "name": t.name,
                    "rows": t.rows,
                    "columns": [c.name for c in t.columns],
                    "data": [
                        [(_finite(c.num[i]) if c.numeric else c.text[i]) if i < len(c) else None for c in t.columns]
                        for i in range(n)
                    ],
                }
            )
        return {"fields": self.fields, "tables": tables, "spans": [list(s) for s in self.spans]}


def _finite(v: float) -> float | None:
    f = float(v)
    return f if np.isfinite(f) else None


def decode(blob: bytes) -> tuple[ReaderOutput, dict[str, Any]]:
    """Read the sandbox's output: an 8-byte header length, a JSON header, then the numeric columns as float64."""
    if len(blob) < 8:
        raise ValueError("no output from the reader")
    (hlen,) = struct.unpack("<Q", blob[:8])
    header = json.loads(blob[8 : 8 + hlen].decode("utf-8"))
    body = memoryview(blob)[8 + hlen :]
    tables = []
    for t in header.get("tables", []):
        cols = []
        for c in t["columns"]:
            if c["kind"] == "num":
                arr = np.frombuffer(body[c["offset"] : c["offset"] + c["nbytes"]], dtype="<f8").copy()
                cols.append(Column(str(c["name"]), True, num=arr))
            else:
                cols.append(Column(str(c["name"]), False, text=[str(x) for x in c["values"]]))
        tables.append(Table(str(t["name"]), cols))
    spans = [(int(s[0]), int(s[1]), str(s[2]) if len(s) > 2 else "") for s in header.get("spans", [])]
    out = ReaderOutput(fields=dict(header.get("fields", {})), tables=tables, spans=spans)
    return out, header
