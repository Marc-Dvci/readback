"""Write a static copy of the web app that plays the saved runs with no server and no model key.

    python scripts/build_static.py site/

Every GET the app makes becomes a file: api/health, api/cases.json, api/runs.json, api/runs/<id>.json,
api/runs/<id>/events.jsonl and the run's output files. The answers come from the real server (FastAPI's test client),
so the static copy shows exactly what the server would. Batch decoding and photo reading need the server: the static
copy hides them.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]


def main(out: Path) -> None:
    os.environ.pop("READBACK_API_KEY", None)
    os.environ.pop("FIREWORKS_API_KEY", None)
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient

    from app.server import app

    client = TestClient(app)

    def get(path: str) -> bytes:
        r = client.get(path)
        r.raise_for_status()
        return r.content

    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "web", out)
    api = out / "api"
    (api / "runs").mkdir(parents=True)
    health = json.loads(get("/api/health"))
    health.update({"live": False, "static": True, "model": None, "live_runs": 0})
    (api / "health").write_text(json.dumps(health), encoding="utf-8")
    (api / "cases.json").write_bytes(get("/api/cases"))
    runs = json.loads(get("/api/runs"))
    (api / "runs.json").write_text(json.dumps(runs), encoding="utf-8")
    for r in runs:
        rid = r["id"]
        state = json.loads(get(f"/api/runs/{rid}"))
        (api / "runs" / f"{rid}.json").write_text(json.dumps(state), encoding="utf-8")
        folder = api / "runs" / rid
        (folder / "files").mkdir(parents=True)
        lines = [
            line[len("data: ") :]
            for line in get(f"/api/runs/{rid}/events?speed=0").decode("utf-8").split("\n")
            if line.startswith("data: ") and line != "data: {}"
        ]
        (folder / "events.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        for f in state["files"]:
            name = f["name"] if isinstance(f, dict) else f
            (folder / "files" / name).write_bytes(get(f"/api/runs/{rid}/files/{quote(name)}"))
        print(f"{rid}: {len(lines)} events, {len(state['files'])} files")
    print(f"wrote {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "site").resolve())
