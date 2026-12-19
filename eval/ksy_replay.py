"""Run the .ksy step again on the verified readers of a saved run, without decoding again.

    python -m eval.ksy_replay --label readback --repeats 3

For each case the reader that a run verified is run again, and the model gets the same first message, its reader and
the .ksy request, then the usual compile, parse and coverage feedback. Prints how many .ksy specs passed per case and
writes eval/results/ksy-<label>.json.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.agent import KSY_TURNS, DecodeRun, locate_checks  # noqa: E402
from app.checks import Check  # noqa: E402
from app.llm import ULTRA_FAST, Endpoint, FireworksLLM  # noqa: E402
from eval.run_eval import RESULTS, RUNS, best_code, load_cases  # noqa: E402
from eval.score import CASES  # noqa: E402


def replay(case: dict[str, Any], code: str, endpoint: Endpoint, turns: int) -> dict[str, Any]:
    events: list[dict[str, Any]] = []
    run = DecodeRun(
        case["id"],
        CASES / case["file"],
        [Check.from_dict(c) for c in case["checks"]],
        case["hints"],
        FireworksLLM(endpoint),
        emit=lambda ev: events.append(ev) if ev["type"] in ("ksy", "model", "token") else None,
        ksy_turns=turns,
    )
    run.state.started = time.perf_counter()
    att = run._attempt(code, 1)
    messages = run._opening(locate_checks(run.data, run.visible))
    messages.append({"role": "assistant", "content": f"```python\n{code}\n```"})
    started = time.perf_counter()
    run.state.best = att
    run._ksy_phase(messages)
    tries = [e for e in events if e["type"] == "ksy"]
    return {
        "case": case["id"],
        "ok": run.state.ksy is not None,
        "tries": len(tries),
        "seconds": round(time.perf_counter() - started, 2),
        "stages": [e["stage"] for e in tries],
        "last_error": (tries[-1]["error"][-300:] if tries and not tries[-1]["ok"] else ""),
        "answers": [] if run.state.ksy else answers(events),
    }


def answers(events: list[dict[str, Any]]) -> list[str]:
    """The model's answers, for a case where no spec passed."""
    texts: dict[int, list[str]] = {}
    for e in events:
        if e["type"] == "token":
            texts.setdefault(e["n"], []).append(e["text"])
    return ["".join(t)[-1500:] for _, t in sorted(texts.items())]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="readback")
    ap.add_argument("--cases", default="")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--turns", type=int, default=None, help="tries per spec (default: the app's)")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    key = os.environ.get("READBACK_API_KEY")
    if not key:
        sys.exit("set READBACK_API_KEY")
    endpoint = Endpoint(api_key=key, model=ULTRA_FAST, label="ksy-replay", reasoning_effort="none")
    jobs = []
    for case in load_cases([c for c in args.cases.split(",") if c] or None):
        folder = RUNS / args.label / case["id"]
        if case["expect"] != "verified" or not (folder / "events.jsonl").exists():
            continue
        events = [json.loads(x) for x in (folder / "events.jsonl").read_text(encoding="utf-8").split("\n") if x.strip()]
        code = best_code(events)
        if code:
            jobs += [(case, code)] * args.repeats
    turns = args.turns if args.turns is not None else KSY_TURNS
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(lambda j: replay(j[0], j[1], endpoint, turns), jobs))
    by_case: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_case.setdefault(r["case"], []).append(r)
    for cid, rs in by_case.items():
        print(
            f"{cid:24s} {sum(r['ok'] for r in rs)}/{len(rs)}  tries {[r['tries'] for r in rs]}  "
            f"{[r['seconds'] for r in rs]}  {rs[-1]['last_error'][:90]!r}"
        )
    print(f"specs kept: {sum(r['ok'] for r in rows)} of {len(rows)}")
    out = Path(args.out) if args.out else RESULTS / f"ksy-{args.label}.json"
    out.write_text(json.dumps({"turns": turns, "rows": rows}, indent=2) + "\n", encoding="utf-8", newline="\n")
    out.with_suffix(".md").write_text(summary(args.label, turns, rows), encoding="utf-8", newline="\n")


def summary(label: str, turns: int, rows: list[dict[str, Any]]) -> str:
    """The replay as a table: specs kept, tries and seconds per case."""
    by_case: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_case.setdefault(r["case"], []).append(r)
    lines = [
        f"# The .ksy step, replayed on the verified readers of `{label}`",
        "",
        f"Each replay gives the model the first message, its verified reader and the .ksy request, with up to {turns} "
        "tries. A spec is kept when it compiles with the official Kaitai Struct compiler, parses the whole file and "
        "describes at least 90 % of the bytes the reader reads. Run: `python -m eval.ksy_replay --repeats 3`.",
        "",
        "| Case | Specs kept | Tries per replay | Seconds per replay |",
        "|---|---|---|---|",
    ]
    for cid, rs in by_case.items():
        tries = ", ".join(str(r["tries"]) for r in rs)
        secs = ", ".join(f"{r['seconds']:.1f}" for r in rs)
        lines.append(f"| `{cid}` | {sum(r['ok'] for r in rs)} of {len(rs)} | {tries} | {secs} |")
    secs = sorted(r["seconds"] for r in rows)
    lines += [
        "",
        f"Specs kept: {sum(r['ok'] for r in rows)} of {len(rows)}. Median time per replay: {secs[len(secs) // 2]:.1f} s.",
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
