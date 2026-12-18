"""The real web app in a headless browser: a saved run plays to its verdict, batch decoding works, and axe-core
finds no serious accessibility problem. The run itself comes from a scripted model, the only part scripted.

Needs Playwright's Chromium (`python -m playwright install chromium`) and `npm ci --prefix tests/e2e`.
"""

import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn

from app import server
from app.agent import Budget
from app.checks import Check
from app.llm import ScriptedLLM
from app.runs import Registry
from tests.helpers import FID, FID_READER, RAW_READER, fenced

pytestmark = [pytest.mark.e2e, pytest.mark.timeout(180)]
AXE = Path(__file__).parent / "e2e" / "node_modules" / "axe-core" / "axe.min.js"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, str]]:
    import json

    tmp = tmp_path_factory.mktemp("e2e")
    maker = Registry(tmp / "runs")
    checks = json.loads((server.CASES_DIR / "observed" / "chemstation-fid-2019.json").read_text())
    ksy = (Path(__file__).parent / "fid.ksy").read_text(encoding="utf-8")
    llm = ScriptedLLM([fenced(RAW_READER), fenced(FID_READER), f"```yaml\n{ksy}```"])
    run = maker.start(
        FID.name,
        FID.read_bytes(),
        [Check.from_dict(c) for c in checks["checks"]],
        checks["hints"],
        llm,
        Budget(60, 10),
        case_id="chemstation-fid-2019",
    )
    while not run.done:
        time.sleep(0.1)
    old = server.registry
    server.registry = Registry(tmp / "live", saved_dir=tmp / "runs")
    port = free_port()
    srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    while not srv.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", run.id
    srv.should_exit = True
    thread.join(10)
    server.registry = old


@pytest.fixture(scope="module")
def page(site: tuple[str, str]) -> Iterator[object]:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--mute-audio"])
        pg = browser.new_page(viewport={"width": 1600, "height": 1000})
        errors: list[str] = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.errors = errors  # type: ignore[attr-defined]
        yield pg
        browser.close()


def test_the_landing_page_lists_samples_and_saved_runs(site: tuple[str, str], page: object) -> None:
    base, _ = site
    pg = page
    pg.goto(base + "/?case=chemstation-fid-2019")  # type: ignore[attr-defined]
    pg.wait_for_selector("#saved-list button")  # type: ignore[attr-defined]
    assert pg.locator("#sample option").count() == 13  # type: ignore[attr-defined]
    assert pg.locator("#checks-edit li").count() == 5  # type: ignore[attr-defined]
    assert "no model key" in pg.inner_text("#server-status")  # type: ignore[attr-defined]
    assert pg.is_disabled("#go")  # type: ignore[attr-defined]


def test_a_saved_run_plays_to_its_verdict_with_its_outputs(site: tuple[str, str], page: object) -> None:
    base, run_id = site
    pg = page
    pg.goto(f"{base}/?run={run_id}&speed=0")  # type: ignore[attr-defined]
    pg.wait_for_selector("#verdict.verified", timeout=20000)  # type: ignore[attr-defined]
    assert pg.inner_text("#v-label") == "VERIFIED"  # type: ignore[attr-defined]
    assert pg.locator("#checks-live li.matched").count() == 5  # type: ignore[attr-defined]
    files = pg.inner_text("#files")  # type: ignore[attr-defined]
    assert "reader.py" in files and ".ksy" in files and "readback.zip" in files
    assert pg.is_visible("#chart")  # type: ignore[attr-defined]
    assert "Reader 1: 0 of 4 shown values" in pg.inner_text("#log")  # type: ignore[attr-defined]
    assert ".ksy 1: compiled" in pg.inner_text("#log")  # type: ignore[attr-defined]
    assert pg.errors == []  # type: ignore[attr-defined]


def test_the_reader_decodes_another_file_from_the_page(site: tuple[str, str], page: object) -> None:
    base, run_id = site
    pg = page
    pg.goto(f"{base}/?run={run_id}&speed=0")  # type: ignore[attr-defined]
    pg.wait_for_selector("#verdict.verified", timeout=20000)  # type: ignore[attr-defined]
    pg.click("#batch-sample")  # type: ignore[attr-defined]
    pg.wait_for_selector(".batch-head", timeout=20000)  # type: ignore[attr-defined]
    assert "1 of 1 files decoded" in pg.inner_text(".batch-head")  # type: ignore[attr-defined]


def test_axe_finds_no_serious_accessibility_problem(site: tuple[str, str], page: object) -> None:
    base, run_id = site
    pg = page
    pg.goto(f"{base}/?run={run_id}&speed=0")  # type: ignore[attr-defined]
    pg.wait_for_selector("#verdict.verified", timeout=20000)  # type: ignore[attr-defined]
    pg.add_script_tag(path=str(AXE))  # type: ignore[attr-defined]
    result = pg.evaluate("axe.run(document, {resultTypes: ['violations']})")  # type: ignore[attr-defined]
    serious = [v["id"] for v in result["violations"] if v["impact"] in ("serious", "critical")]
    assert serious == []
