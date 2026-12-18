"""The HTTP API and the web app on one port.

    python -m uvicorn app.server:app --port 8787

Live decodes need READBACK_API_KEY (a Fireworks Nexus or platform key). Without one, the saved runs, the case set and
batch decoding with a saved reader all work.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import tempfile
import time
import zipfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from . import photo as photo_module
from .agent import Budget
from .checks import Check
from .export import safe_name, table_csv
from .llm import LLM, NEXUS_AUTO, Endpoint, FireworksLLM, lane_endpoints
from .runs import Registry, Run, batch

ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = Path(os.environ.get("APP_WEB_DIR") or ROOT / "web")
CASES_DIR = ROOT / "cases"
DATA_DIR = Path(os.environ.get("READBACK_DATA_DIR") or ROOT / "data" / "runs")
SAVED_DIR = Path(os.environ.get("READBACK_SAVED_DIR") or ROOT / "runs")
MAX_FILE = int(os.environ.get("READBACK_MAX_FILE_MB", "16")) * 1024 * 1024
MAX_BATCH_FILES = 500
MAX_LIVE = int(os.environ.get("READBACK_MAX_LIVE", "2"))
LANES = int(os.environ.get("READBACK_LANES", "2"))
BUDGETS = (60, 120, 180, 300, 600)

app = FastAPI(title="Readback", version=__version__)
DATA_DIR.mkdir(parents=True, exist_ok=True)
registry = Registry(DATA_DIR, SAVED_DIR)


def _cases() -> list[dict[str, Any]]:
    path = CASES_DIR / "manifest.json"
    if not path.exists():
        return []
    cases: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    for c in cases:
        obs = json.loads((CASES_DIR / "observed" / f"{c['id']}.json").read_text(encoding="utf-8"))
        c["checks"], c["hints"] = obs["checks"], obs["hints"]
        c["name"] = Path(c["file"]).name
    return cases


def _case(case_id: str) -> dict[str, Any]:
    case = next((c for c in _cases() if c["id"] == case_id), None)
    if case is None:
        raise HTTPException(404, "no such case")
    return case


def _endpoint() -> Endpoint | None:
    return Endpoint.from_env()


@app.get("/api/health")
def health() -> dict[str, Any]:
    ep = _endpoint()
    return {
        "status": "ok",
        "version": __version__,
        "live": ep is not None,
        "model": ep.label if ep else None,
        "saved_runs": len(registry.saved()),
        "live_runs": registry.live,
    }


@app.get("/api/cases")
def cases() -> list[dict[str, Any]]:
    keys = ("id", "title", "format", "year", "name", "bytes", "checks", "hints", "expect", "licence", "source")
    return [{**{k: c.get(k) for k in keys}, "has_sibling": bool(c.get("sibling"))} for c in _cases()]


@app.get("/api/cases/{case_id}/file")
def case_file(case_id: str, sibling: bool = False) -> FileResponse:
    c = _case(case_id)
    rel = c.get("sibling") if sibling else c["file"]
    if not rel:
        raise HTTPException(404, "this case has no sibling file")
    return FileResponse(CASES_DIR / rel, filename=Path(rel).name, media_type="application/octet-stream")


def _parse_checks(raw: str) -> list[Check]:
    try:
        checks = [Check.from_dict(d) for d in json.loads(raw)]
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(422, f"checks: {e}") from e
    if not checks:
        raise HTTPException(422, "add at least one value you can still see")
    if len(checks) > 30:
        raise HTTPException(422, "at most 30 checks")
    return checks


async def _read_upload(f: UploadFile) -> bytes:
    data = await f.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise HTTPException(413, f"files up to {MAX_FILE // (1024 * 1024)} MB")
    if not data:
        raise HTTPException(422, f"{f.filename} is empty")
    return data


@app.post("/api/runs")
async def start_run(
    checks: Annotated[str, Form()],
    hints: Annotated[str, Form()] = "[]",
    budget: Annotated[int, Form()] = 180,
    case_id: Annotated[str | None, Form()] = None,
    file: Annotated[UploadFile | None, File()] = None,
    extra: Annotated[list[UploadFile] | None, File()] = None,
) -> dict[str, Any]:
    ep = _endpoint()
    if ep is None:
        raise HTTPException(503, "This server has no model key. Open a saved run, or run Readback with your own key.")
    if registry.live >= MAX_LIVE:
        raise HTTPException(429, "Decodes are running already. Try again in a few minutes.")
    check_list = _parse_checks(checks)
    try:
        hint_list = [str(h)[:300] for h in json.loads(hints)][:10]
    except ValueError as e:
        raise HTTPException(422, "hints must be a JSON list of strings") from e
    if case_id:
        c = _case(case_id)
        name, data = Path(c["file"]).name, (CASES_DIR / c["file"]).read_bytes()
    elif file is not None:
        name, data = file.filename or "file.bin", await _read_upload(file)
    else:
        raise HTTPException(422, "send a file or choose a sample")
    extras = [(f.filename or f"extra{i}", await _read_upload(f)) for i, f in enumerate(extra or [])][:8]
    seconds = min(BUDGETS, key=lambda b: abs(b - budget))
    llms: list[LLM] = [FireworksLLM(e) for e in lane_endpoints(ep, LANES)]
    run = registry.start(name, data, check_list, hint_list, llms, Budget(seconds=seconds), extras, case_id)
    return {"id": run.id}


MAX_PHOTO = 10 * 1024 * 1024


@app.post("/api/extract")
async def extract_photo(photo: Annotated[UploadFile, File()]) -> dict[str, Any]:
    """Read the values a user can still see from a photo. The user confirms them before any decode."""
    ep = _endpoint()
    if ep is not None:  # the photo has its own model: Nexus Auto unless READBACK_PHOTO_MODEL names one
        ep = dataclasses.replace(ep, model=os.environ.get("READBACK_PHOTO_MODEL") or NEXUS_AUTO)
    if ep is None:
        raise HTTPException(503, "This server has no model key. Type the values instead.")
    mime = (photo.content_type or "").lower()
    if mime not in photo_module.MIME:
        raise HTTPException(415, "a PNG, JPEG, WebP or GIF image")
    data = await photo.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO or not data:
        raise HTTPException(413, "images up to 10 MB")
    try:
        result = await asyncio.to_thread(photo_module.extract, data, mime, ep)
    except Exception as e:  # noqa: BLE001 - any model failure becomes a clear message
        raise HTTPException(502, f"the photo could not be read: {type(e).__name__}") from e
    return {
        "checks": result.checks,
        "hints": result.hints,
        "dropped": result.dropped,
        "model": result.model,
        "seconds": result.seconds,
    }


def _run(run_id: str) -> Run:
    run = registry.get(run_id)
    if run is None:
        raise HTTPException(404, "no such run")
    return run


@app.get("/api/runs")
def list_runs() -> list[dict[str, Any]]:
    out = []
    for r in registry.saved():
        v = r.verdict or {}
        out.append(
            {
                **{k: r.meta.get(k) for k in ("id", "file", "size", "model", "case", "created", "title")},
                **{k: v.get(k) for k in ("verified", "matched", "total", "seconds", "attempts", "turns")},
                "served_models": v.get("served_models"),
            }
        )
    return out


@app.get("/api/runs/{run_id}")
def run_state(run_id: str) -> dict[str, Any]:
    run = _run(run_id)
    outputs = next((e for e in reversed(run.events) if e.get("type") == "outputs"), None)
    return {
        "meta": run.meta,
        "done": run.done,
        "saved": run.saved,
        "verdict": run.verdict,
        "files": outputs["files"] if outputs else [],
    }


@app.get("/api/runs/{run_id}/events")
async def run_events(run_id: str, request: Request, speed: float = 0.0) -> StreamingResponse:
    """Server-sent events. A finished run plays back at `speed` times its real pace (0: all at once)."""
    run = _run(run_id)
    was_done = run.done

    async def stream() -> AsyncIterator[bytes]:
        sent = 0
        last_t = 0.0
        while True:
            events, done = await asyncio.to_thread(run.wait, sent, 10.0)
            for ev in events:
                if speed > 0 and was_done:
                    t = float(ev.get("t", last_t))
                    gap = max(0.0, t - last_t) / speed
                    if gap > 0:
                        await asyncio.sleep(min(gap, 2.0))
                    last_t = t
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode()
                if await request.is_disconnected():
                    return
            sent += len(events)
            if done and sent >= len(run.events):
                yield b"event: end\ndata: {}\n\n"
                return
            if not events:
                yield b": keep-alive\n\n"

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


@app.get("/api/runs/{run_id}/files/{name}")
def run_file(run_id: str, name: str) -> FileResponse:
    run = _run(run_id)
    folder = (run.folder / "out").resolve()
    path = (folder / safe_name(name)).resolve()
    if path.parent != folder or not path.is_file():
        raise HTTPException(404, "no such file")
    return FileResponse(path, filename=path.name)


@app.get("/api/runs/{run_id}/input")
def run_input(run_id: str) -> FileResponse:
    run = _run(run_id)
    return FileResponse(run.input_path, filename=run.input_path.name, media_type="application/octet-stream")


@app.post("/api/runs/{run_id}/batch")
async def run_batch(run_id: str, files: Annotated[list[UploadFile], File()]) -> JSONResponse:
    """Decode more files with the run's reader. No model is called."""
    run = _run(run_id)
    code = run.best_code()
    if not code or not (run.verdict or {}).get("verified"):
        raise HTTPException(409, "this run has no verified reader")
    if len(files) > MAX_BATCH_FILES:
        raise HTTPException(413, f"at most {MAX_BATCH_FILES} files at a time")
    with tempfile.TemporaryDirectory(prefix="readback-batch-") as tmp:
        paths = []
        for i, f in enumerate(files):
            p = Path(tmp) / f"{i:04d}_{safe_name(f.filename or 'file')}"
            p.write_bytes(await _read_upload(f))
            paths.append(p)
        return JSONResponse(await asyncio.to_thread(_batch_result, run, code, paths))


@app.post("/api/runs/{run_id}/batch-sample")
async def run_batch_sample(run_id: str) -> JSONResponse:
    """Decode the sample's sibling: a file of the same format that the reader never saw."""
    run = _run(run_id)
    code = run.best_code()
    case_id = run.meta.get("case")
    if not code or not case_id:
        raise HTTPException(409, "this run has no verified reader or no sample")
    c = _case(case_id)
    if not c.get("sibling"):
        raise HTTPException(404, "this sample has no sibling file")
    return JSONResponse(await asyncio.to_thread(_batch_result, run, code, [CASES_DIR / c["sibling"]]))


MAX_ZIP_VALUES = 5_000_000  # past this, the CSVs are left to reader.py on the user's machine


def _batch_result(run: Run, code: str, paths: list[Path]) -> dict[str, Any]:
    result, seconds = batch(code, paths)
    out_dir = run.folder / "out"
    out_dir.mkdir(exist_ok=True)
    rows: list[dict[str, Any]] = []
    outputs = result.outputs or [None] * len(paths)
    errors = result.errors or [result.error] * len(paths)
    values = sum(len(c.num) for o in outputs if o is not None for t in o.tables for c in t.numeric_columns())
    zip_name = f"batch-{time.strftime('%H%M%S')}.zip" if values <= MAX_ZIP_VALUES else None
    z = zipfile.ZipFile(out_dir / zip_name, "w", zipfile.ZIP_DEFLATED) if zip_name else None
    try:
        for p, out, err in zip(paths, outputs, errors, strict=False):
            name = p.name.split("_", 1)[1] if p.name[:4].isdigit() and "_" in p.name else p.name
            if out is None:
                rows.append({"file": name, "ok": False, "error": (err or "no output")[-300:]})
                continue
            stem = Path(name).stem
            if z is not None:
                for t in out.tables:
                    z.writestr(f"{stem}.{safe_name(t.name)}.csv", table_csv(t))
                z.writestr(f"{stem}.fields.json", json.dumps(out.fields, indent=2, ensure_ascii=False, default=str))
            main = max(out.tables, key=lambda t: t.rows, default=None)
            rows.append(
                {
                    "file": name,
                    "ok": True,
                    "tables": len(out.tables),
                    "rows": main.rows if main else 0,
                    "values": sum(len(c.num) for t in out.tables for c in t.numeric_columns()),
                    "fields": len(out.fields),
                    "first": [f"{k} = {v}" for k, v in list(out.fields.items())[:3]],
                }
            )
    finally:
        if z is not None:
            z.close()
    ok = sum(bool(r["ok"]) for r in rows)
    return {
        "files": rows,
        "decoded": ok,
        "total": len(rows),
        "seconds": round(seconds, 2),
        "values": values,
        "bytes": sum(p.stat().st_size for p in paths),
        "zip": zip_name,
    }


# Mounted last, so /api/* wins.
if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
