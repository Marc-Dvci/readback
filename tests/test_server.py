"""The HTTP entry points, through the test client, with a scripted model behind them."""

import json
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import __version__, server
from app.llm import Endpoint, ScriptedLLM
from app.runs import Registry
from tests.helpers import FID, FID_READER, FID_SIBLING, RAW_READER, fenced

pytestmark = [pytest.mark.integration, pytest.mark.timeout(120)]
FID_CHECKS = json.loads((server.CASES_DIR / "observed" / "chemstation-fid-2019.json").read_text())["checks"]


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(server, "registry", Registry(tmp_path / "runs"))
    monkeypatch.setattr(server, "_endpoint", lambda: None)
    return TestClient(server.app)


@pytest.fixture
def live(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """A server with a key whose model answers from the list each test appends to."""
    scripts: list[list[str]] = []
    monkeypatch.setattr(server, "_endpoint", lambda: Endpoint(api_key="test", label="scripted"))
    monkeypatch.setattr(server, "FireworksLLM", lambda ep: ScriptedLLM(scripts.pop(0)))
    monkeypatch.setattr(server, "LANES", 1)
    return scripts


def events(client: TestClient, run_id: str) -> list[dict[str, Any]]:
    out = []
    with client.stream("GET", f"/api/runs/{run_id}/events") as r:
        for line in r.iter_lines():
            if line.startswith("data: ") and line != "data: {}":
                out.append(json.loads(line[6:]))
    return out


def start(client: TestClient, **data: Any) -> str:
    r = client.post("/api/runs", data={"checks": json.dumps(FID_CHECKS), **data})
    assert r.status_code == 200, r.text
    return str(r.json()["id"])


def test_health_reports_whether_live_decodes_are_possible(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["version"] == __version__ and body["live"] is False


def test_the_case_set_is_listed_with_its_checks(client: TestClient) -> None:
    cases = client.get("/api/cases").json()
    assert len(cases) == 12
    fid = next(c for c in cases if c["id"] == "chemstation-fid-2019")
    assert fid["checks"] == FID_CHECKS and fid["has_sibling"] is True


def test_a_case_file_downloads_byte_for_byte(client: TestClient) -> None:
    r = client.get("/api/cases/chemstation-fid-2019/file")
    assert r.content == FID.read_bytes()


def test_without_a_key_a_decode_is_refused_with_a_way_forward(client: TestClient) -> None:
    r = client.post("/api/runs", data={"checks": json.dumps(FID_CHECKS), "case_id": "chemstation-fid-2019"})
    assert r.status_code == 503 and "saved run" in r.json()["detail"]


@pytest.mark.parametrize(
    ("checks", "message"),
    [("[]", "at least one value"), ("not json", "checks"), ('[{"kind": "colour"}]', "unknown check kind")],
)
def test_bad_checks_are_refused(live: list[list[str]], client: TestClient, checks: str, message: str) -> None:
    r = client.post("/api/runs", data={"checks": checks, "case_id": "chemstation-fid-2019"})
    assert r.status_code == 422 and message in r.json()["detail"]


def test_a_decode_streams_its_events_and_leaves_files(live: list[list[str]], client: TestClient) -> None:
    ksy = (Path(__file__).parent / "fid.ksy").read_text(encoding="utf-8")
    live.append([fenced(RAW_READER), fenced(FID_READER), f"```yaml\n{ksy}```"])
    run_id = start(client, case_id="chemstation-fid-2019", budget="60")
    evs = events(client, run_id)
    assert next(e for e in evs if e["type"] == "ksy")["ok"] is True
    types = [e["type"] for e in evs]
    assert types[:2] == ["start", "scan"] and "attempt" in types
    verdict = next(e for e in evs if e["type"] == "verdict")
    assert verdict["verified"] is True and verdict["matched"] == 5
    outputs = evs[-1]
    assert outputs["type"] == "outputs" and outputs["chart"]["rows"] == 10197
    assert {"reader.py", "yellow.D_FID1A.ksy"} <= set(outputs["files"])
    reader = client.get(f"/api/runs/{run_id}/files/reader.py").text
    assert "def read(data)" in reader and "_readback_main" in reader
    state = client.get(f"/api/runs/{run_id}").json()
    assert state["done"] and state["verdict"]["verified"]


def test_an_uploaded_file_is_decoded_the_same_way(live: list[list[str]], client: TestClient) -> None:
    live.append([fenced(FID_READER)])
    r = client.post(
        "/api/runs",
        data={"checks": json.dumps(FID_CHECKS)},
        files={"file": ("run.ch", FID.read_bytes(), "application/octet-stream")},
    )
    evs = events(client, r.json()["id"])
    assert next(e for e in evs if e["type"] == "verdict")["verified"] is True


def test_a_verified_reader_decodes_more_files_without_a_model(live: list[list[str]], client: TestClient) -> None:
    live.append([fenced(FID_READER)])
    run_id = start(client, case_id="chemstation-fid-2019")
    events(client, run_id)
    files = [
        ("files", ("a.ch", FID.read_bytes())),
        ("files", ("b.ch", FID_SIBLING.read_bytes())),
        ("files", ("junk.ch", b"\x00" * 10)),
    ]
    res = client.post(f"/api/runs/{run_id}/batch", files=files).json()
    assert res["decoded"] == 2 and res["total"] == 3
    assert [f["ok"] for f in res["files"]] == [True, True, False]
    assert client.get(f"/api/runs/{run_id}/files/{res['zip']}").status_code == 200
    sample = client.post(f"/api/runs/{run_id}/batch-sample").json()
    assert sample["decoded"] == 1 and sample["files"][0]["rows"] == 9000 and sample["values"] == 18000


def test_batch_needs_a_verified_reader(live: list[list[str]], client: TestClient) -> None:
    live.append([fenced(RAW_READER)])
    run_id = start(client, case_id="chemstation-fid-2019", budget="60")
    events(client, run_id)
    r = client.post(f"/api/runs/{run_id}/batch", files=[("files", ("a.ch", FID.read_bytes()))])
    assert r.status_code == 409


def test_run_files_cannot_escape_the_run_folder(live: list[list[str]], client: TestClient) -> None:
    live.append([fenced(FID_READER)])
    run_id = start(client, case_id="chemstation-fid-2019")
    events(client, run_id)
    assert client.get(f"/api/runs/{run_id}/files/..%2F..%2Fmeta.json").status_code == 404
    assert client.get("/api/runs/nope/files/reader.py").status_code == 404


def test_saved_runs_are_listed_and_play_back(live: list[list[str]], client: TestClient, tmp_path: Path) -> None:
    live.append([fenced(FID_READER)])
    run_id = start(client, case_id="chemstation-fid-2019")
    events(client, run_id)
    server.registry = Registry(tmp_path / "other", saved_dir=tmp_path / "runs")
    listed = client.get("/api/runs").json()
    assert [r["id"] for r in listed] == [run_id] and listed[0]["verified"] is True
    t0 = time.perf_counter()
    assert events(client, run_id)[-1]["type"] == "outputs"
    assert time.perf_counter() - t0 < 5


def test_too_many_live_decodes_are_refused(live: list[list[str]], client: TestClient) -> None:
    server.registry.live = server.MAX_LIVE
    r = client.post("/api/runs", data={"checks": json.dumps(FID_CHECKS), "case_id": "chemstation-fid-2019"})
    assert r.status_code == 429


def test_a_photo_becomes_checks_the_user_can_confirm(
    live: list[list[str]], client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import photo

    reply = (
        '{"checks": [{"kind": "text", "value": "DD-ALK6B.M", "note": "method"},'
        ' {"kind": "point", "x": "6.049", "y": "820.383"}, {"kind": "point", "x": "six"}],'
        ' "hints": ["DAD signal at 254 nm"]}'
    )
    monkeypatch.setattr(photo, "extract", lambda data, mime, ep: photo.parse_extraction(reply))
    r = client.post("/api/extract", files={"photo": ("p.png", b"\x89PNG fake", "image/png")})
    body = r.json()
    assert r.status_code == 200 and len(body["checks"]) == 2 and body["dropped"] == 1
    assert body["hints"] == ["DAD signal at 254 nm"]


def test_a_photo_needs_an_image_and_a_key(client: TestClient) -> None:
    assert client.post("/api/extract", files={"photo": ("p.png", b"x", "image/png")}).status_code == 503
