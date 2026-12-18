"""Runs the server knows about: live decodes in background threads, and saved runs loaded from disk.

Every run keeps its events in order. A browser that connects late gets the past events first, then the new ones.
A finished run leaves its folder: the input file, events.jsonl, meta.json and the outputs.
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from .agent import Budget, DecodeRun
from .checks import Check, Report, compare
from .export import bundle, safe_name, standalone_reader, table_csv
from .llm import LLM
from .output import ReaderOutput, Table
from .sandbox import RunResult, run_reader

Event = dict[str, Any]
CHART_POINTS = 2400


@dataclass
class Run:
    id: str
    folder: Path
    meta: dict[str, Any]
    events: list[Event] = field(default_factory=list)
    done: bool = False
    saved: bool = False
    cond: threading.Condition = field(default_factory=threading.Condition)

    def add(self, event: Event) -> None:
        with self.cond:
            self.events.append(event)
            self.cond.notify_all()

    def finish(self) -> None:
        with self.cond:
            self.done = True
            self.cond.notify_all()

    def wait(self, since: int, timeout: float = 15.0) -> tuple[list[Event], bool]:
        with self.cond:
            if since >= len(self.events) and not self.done:
                self.cond.wait(timeout)
            return self.events[since:], self.done

    @property
    def input_path(self) -> Path:
        return self.folder / "input" / str(self.meta["file"])

    @property
    def verdict(self) -> Event | None:
        return next((e for e in reversed(self.events) if e.get("type") == "verdict"), None)

    def best_code(self) -> str | None:
        v = self.verdict
        if not v or v.get("best_attempt") is None:
            return None
        k = v["best_attempt"]
        return next((e["code"] for e in self.events if e.get("type") == "attempt" and e.get("k") == k), None)


def new_run_id() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)


def chart_series(out: ReaderOutput, report: Report | None) -> dict[str, Any] | None:
    """The decoded signal, cut to at most CHART_POINTS points with min/max per bucket, and the user's points."""
    table: Table | None = None
    xcol = ycol = None
    if report is not None:
        for r in report.results:
            if r.matched and r.check.kind == "point":
                table = next((t for t in out.tables if t.name == r.table), None)
                if table is not None:
                    xcol = next((c for c in table.columns if c.name == r.axis), None)
                    py = float(r.check.y)
                    for c in table.numeric_columns():
                        if c is not xcol and len(c.num) and np.nanmin(np.abs(c.num - py)) <= abs(py) * 1e-3 + 1e-3:
                            ycol = c
                            break
                break
    if table is None:
        # No point check placed the axis: chart only a table that has a steadily rising axis column.
        from .checks import _axis_columns

        candidates = [(t, _axis_columns(t)) for t in out.tables if len(t.numeric_columns()) > 1]
        candidates = [(t, axes) for t, axes in candidates if axes]
        if not candidates:
            return None
        table, axes = max(candidates, key=lambda ta: ta[0].rows)
        xcol = axes[0]
        others = [c for c in table.numeric_columns() if c is not xcol]
        if not others:
            return None
        ycol = others[0]
    if ycol is None:
        nums = [c for c in table.numeric_columns() if c is not xcol]
        if not nums:
            return None
        ycol = nums[0]
    n = len(ycol.num)
    x = xcol.num[:n] if xcol is not None else np.arange(n, dtype=float)
    y = ycol.num
    if n > CHART_POINTS:
        idx: list[int] = []
        edges = np.linspace(0, n, CHART_POINTS // 2 + 1, dtype=int)
        for a, b in zip(edges[:-1], edges[1:], strict=True):
            if b <= a:
                continue
            seg = y[a:b]
            if not np.isfinite(seg).any():
                continue
            i, j = a + int(np.nanargmin(seg)), a + int(np.nanargmax(seg))
            idx.extend(sorted({i, j}))
        x, y = x[idx], y[idx]
    points = []
    if report is not None:
        points = [[float(r.check.x), float(r.check.y), r.matched] for r in report.results if r.check.kind == "point"]
    keep = np.isfinite(x) & np.isfinite(y)
    return {
        "table": table.name,
        "x_name": xcol.name if xcol is not None else "index",
        "y_name": ycol.name,
        "rows": n,
        "x": [round(float(v), 9) for v in x[keep]],
        "y": [round(float(v), 9) for v in y[keep]],
        "points": points,
    }


class Registry:
    def __init__(self, data_dir: Path, saved_dir: Path | None = None) -> None:
        self.data_dir = data_dir
        self.saved_dir = saved_dir
        self.runs: dict[str, Run] = {}
        self.lock = threading.Lock()
        self.live = 0
        if saved_dir and saved_dir.is_dir():
            for d in sorted(saved_dir.iterdir()):
                if (d / "events.jsonl").exists():
                    run = load_run(d, saved=True)
                    self.runs[run.id] = run

    def get(self, run_id: str) -> Run | None:
        return self.runs.get(run_id)

    def saved(self) -> list[Run]:
        return [r for r in self.runs.values() if r.saved]

    def start(
        self,
        file_name: str,
        data: bytes,
        checks: list[Check],
        hints: list[str],
        llm: LLM | list[LLM],
        budget: Budget,
        extra: list[tuple[str, bytes]] | None = None,
        case_id: str | None = None,
    ) -> Run:
        run_id = new_run_id()
        folder = self.data_dir / run_id
        (folder / "input").mkdir(parents=True)
        name = safe_name(file_name)
        (folder / "input" / name).write_bytes(data)
        extra_paths = []
        for ename, edata in extra or []:
            (folder / "extra").mkdir(exist_ok=True)
            p = folder / "extra" / safe_name(ename)
            p.write_bytes(edata)
            extra_paths.append(p)
        meta = {
            "id": run_id,
            "file": name,
            "size": len(data),
            "checks": [c.to_dict() for c in checks],
            "hints": hints,
            "model": (llm[0] if isinstance(llm, list) else llm).name,
            "budget_s": budget.seconds,
            "case": case_id,
            "created": datetime.now(UTC).isoformat(timespec="seconds"),
            "extra": [p.name for p in extra_paths],
        }
        (folder / "meta.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n"
        )
        run = Run(run_id, folder, meta)
        with self.lock:
            self.runs[run_id] = run
            self.live += 1
        t = threading.Thread(target=self._work, args=(run, checks, hints, llm, budget, extra_paths), daemon=True)
        t.start()
        return run

    def _work(
        self,
        run: Run,
        checks: list[Check],
        hints: list[str],
        llm: LLM | list[LLM],
        budget: Budget,
        extra_paths: list[Path],
    ) -> None:
        log = (run.folder / "events.jsonl").open("a", encoding="utf-8", newline="\n")

        def emit(ev: Event) -> None:
            log.write(json.dumps(ev, ensure_ascii=False) + "\n")
            log.flush()
            run.add(ev)

        try:
            llms = llm if isinstance(llm, list) else [llm]
            DecodeRun(
                run.id,
                run.input_path,
                checks,
                hints,
                llms[0],
                budget,
                extra_paths,
                emit,
                lanes=len(llms),
                lane_llms=llms,
            ).run()
            outputs_event = make_outputs(run, checks)
            if outputs_event:
                emit(outputs_event)
        except Exception as e:  # noqa: BLE001 - the browser must hear about any failure
            emit({"type": "error", "message": f"{type(e).__name__}: {e}"})
        finally:
            log.close()
            run.finish()
            with self.lock:
                self.live -= 1


def make_outputs(run: Run, checks: list[Check]) -> Event | None:
    """Re-run the best reader once, then write reader.py, the CSVs, the fields and a zip into the run's folder."""
    code = run.best_code()
    verdict = run.verdict or {}
    if not code:
        return None
    result = run_reader(code, [run.input_path])
    if not result.ok:
        return None
    out = result.main
    report = compare(checks, out)
    folder = run.folder / "out"
    folder.mkdir(exist_ok=True)
    stem = Path(run.meta["file"]).stem
    model = ", ".join(sorted((verdict.get("served_models") or {}).keys()))
    source = standalone_reader(code, run.meta["file"], report.matched, report.total, model=model)
    (folder / "reader.py").write_text(source, encoding="utf-8", newline="\n")
    files = ["reader.py"]
    for t in out.tables:
        name = f"{stem}.{safe_name(t.name)}.csv"
        (folder / name).write_text(table_csv(t), encoding="utf-8", newline="\n")
        files.append(name)
    (folder / f"{stem}.fields.json").write_text(
        json.dumps(out.fields, indent=2, ensure_ascii=False, default=str), encoding="utf-8", newline="\n"
    )
    files.append(f"{stem}.fields.json")
    spec = next((e for e in reversed(run.events) if e.get("type") == "ksy" and e.get("ok")), None)
    ksy_text = str(spec["ksy"]) if spec else None
    if ksy_text:
        (folder / f"{stem}.ksy").write_text(ksy_text, encoding="utf-8", newline="\n")
        files.append(f"{stem}.ksy")
    (folder / "readback.zip").write_bytes(bundle(source, out, stem, report.to_json(), ksy_text))
    files.append("readback.zip")
    return {
        "type": "outputs",
        "t": verdict.get("seconds", 0),
        "files": files,
        "verified": report.verified,
        "chart": chart_series(out, report),
        "tables": [[t.name, t.rows, len(t.columns)] for t in out.tables],
        "fields": dict(list(out.fields.items())[:60]),
    }


def load_run(folder: Path, saved: bool) -> Run:
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    events = [
        json.loads(line) for line in (folder / "events.jsonl").read_text(encoding="utf-8").split("\n") if line.strip()
    ]
    run = Run(meta["id"], folder, meta, events=events, done=True, saved=saved)
    return run


def batch(code: str, files: list[Path], per_file: float = 3.0) -> tuple[RunResult, float]:
    started = time.perf_counter()
    result = run_reader(code, files, timeout=min(300.0, 10.0 + per_file * len(files)))
    return result, time.perf_counter() - started
