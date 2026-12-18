"""The static copy of the app: every GET answer is a file, and the saved runs replay with no server."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_the_static_copy_holds_every_answer_the_app_asks_for(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("READBACK_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("READBACK_API_KEY", "must-not-be-used")
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_static

    build_static.main(tmp_path / "site")
    site = tmp_path / "site"
    health = json.loads((site / "api" / "health").read_text(encoding="utf-8"))
    assert health["static"] is True and health["live"] is False and health["model"] is None
    runs = json.loads((site / "api" / "runs.json").read_text(encoding="utf-8"))
    assert runs and (site / "index.html").is_file()
    for r in runs:
        state = json.loads((site / "api" / "runs" / f"{r['id']}.json").read_text(encoding="utf-8"))
        events = (site / "api" / "runs" / r["id"] / "events.jsonl").read_text(encoding="utf-8").split("\n")
        types = [json.loads(line)["type"] for line in events if line.strip()]
        assert "verdict" in types
        for f in state["files"]:
            name = f["name"] if isinstance(f, dict) else f
            assert (site / "api" / "runs" / r["id"] / "files" / name).is_file()
    assert "must-not-be-used" not in "".join(
        p.read_text(encoding="utf-8", errors="ignore") for p in site.rglob("*") if p.is_file()
    )
