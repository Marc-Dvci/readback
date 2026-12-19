"""Run the case set against one model endpoint and score every run against the reference readers.

    python -m eval.run_eval --label ultrafast --model accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast
    python -m eval.run_eval --label nexus-auto --model auto --cases chemstation-dad-2006,abf2-ramp

Each run is saved to eval/runs/<label>/<case>/ (events.jsonl, reader.py); the scores go to
eval/results/<label>.json and .md. `--rescore` scores the saved runs again without calling a model.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.agent import KSY_TURNS, Budget, DecodeRun  # noqa: E402
from app.checks import Check  # noqa: E402
from app.llm import Endpoint, FireworksLLM, lane_llms  # noqa: E402
from app.sandbox import run_reader  # noqa: E402
from eval.score import CASES, load_reference, score_file  # noqa: E402

RUNS = ROOT / "eval" / "runs"
RESULTS = ROOT / "eval" / "results"


def load_cases(only: list[str] | None) -> list[dict[str, Any]]:
    manifest = json.loads((CASES / "manifest.json").read_text(encoding="utf-8"))
    cases = [c for c in manifest if not only or c["id"] in only]
    for c in cases:
        obs = json.loads((CASES / "observed" / f"{c['id']}.json").read_text(encoding="utf-8"))
        c["checks"], c["hints"] = obs["checks"], obs["hints"]
    return cases


def run_case(
    case: dict[str, Any],
    endpoint: Endpoint,
    budget: Budget,
    label: str,
    ksy: bool = True,
    think: int = 4000,
    lanes: int = 1,
    blind: bool = False,
) -> dict[str, Any]:
    folder = RUNS / label / case["id"]
    folder.mkdir(parents=True, exist_ok=True)
    checks = [Check.from_dict(c) for c in case["checks"]]
    texts: dict[int, list[str]] = {}
    events: list[dict[str, Any]] = []

    def emit(ev: dict[str, Any]) -> None:
        if ev["type"] == "token":
            texts.setdefault(ev["n"], []).append(ev["text"])
            return
        if ev["type"] == "model":
            ev = {**ev, "text": "".join(texts.pop(ev["n"], []))}
        events.append(ev)

    llms = lane_llms(endpoint, lanes)
    llm = llms[0]
    DecodeRun(
        case["id"],
        CASES / case["file"],
        checks,
        case["hints"],
        llm,
        budget,
        None,
        emit,
        ksy_turns=KSY_TURNS if ksy else 0,
        think_tokens=think,
        lanes=lanes,
        lane_llms=llms,
        blind=blind,
    ).run()
    with (folder / "events.jsonl").open("w", encoding="utf-8") as fh:
        for ev in events:
            fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    return score_case(case, folder)


ONE_SHOT_NOTE = (
    "\n\nThis time you get exactly one answer and no feedback: no probe or script results will come back. "
    "Send one complete reader in a ```python block."
)


def run_one_shot(case: dict[str, Any], endpoint: Endpoint, label: str, think: int) -> dict[str, Any]:
    """The baseline: the same model and the same first view of the file, one reader, no checks fed back."""
    from app.agent import SYSTEM_PROMPT, first_message, locate_checks, parse_blocks

    folder = RUNS / label / case["id"]
    folder.mkdir(parents=True, exist_ok=True)
    checks = [Check.from_dict(c) for c in case["checks"]]
    path = CASES / case["file"]
    data = path.read_bytes()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT + ONE_SHOT_NOTE},
        {"role": "user", "content": first_message(path.name, data, checks, case["hints"], locate_checks(data, checks))},
    ]
    started = time.perf_counter()
    comp = FireworksLLM(endpoint).complete(messages, None, think)
    codes, _, _ = parse_blocks(comp.text)
    events: list[dict[str, Any]] = [
        {"type": "start", "model": endpoint.label, "one_shot": True},
        {"type": "model", "n": 1, "text": comp.text, **comp.metrics()},
    ]
    verified, matched = False, 0
    if codes:
        from app.checks import compare as compare_checks

        run = run_reader(codes[-1], [path])
        report = compare_checks(checks, run.main) if run.ok else None
        verified = bool(report and report.verified)
        matched = report.matched if report else 0
        events.append(
            {
                "type": "attempt",
                "n": 1,
                "k": 1,
                "code": codes[-1],
                "ok": run.ok,
                "report": report.to_json() if report else None,
                "error": run.error,
            }
        )
    seconds = time.perf_counter() - started
    events.append(
        {
            "type": "verdict",
            "verified": verified,
            "reason": "one answer",
            "best_attempt": 1 if codes else None,
            "matched": matched,
            "total": len(checks),
            "turns": 1,
            "attempts": 1 if codes else 0,
            "seconds": round(seconds, 2),
            "model_seconds": round(comp.seconds, 2),
            "completion_tokens": comp.completion_tokens,
            "prompt_tokens": comp.prompt_tokens,
            "served_models": {comp.model: 1},
        }
    )
    with (folder / "events.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for ev in events:
            fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    return score_case(case, folder)


def best_code(events: list[dict[str, Any]]) -> str | None:
    verdict = next((e for e in reversed(events) if e["type"] == "verdict"), None)
    if not verdict or verdict.get("best_attempt") is None:
        return None
    return next((e["code"] for e in events if e["type"] == "attempt" and e["k"] == verdict["best_attempt"]), None)


def attempt_verified(e: dict[str, Any]) -> bool:
    """A reader that reproduced every value shown to the model and the value kept back from it."""
    held = e.get("held") or {}
    return bool((e.get("report") or {}).get("verified")) and (not held.get("count") or held.get("ok") is True)


def score_case(case: dict[str, Any], folder: Path) -> dict[str, Any]:
    events = [json.loads(x) for x in (folder / "events.jsonl").read_text(encoding="utf-8").split("\n") if x.strip()]
    verdict = next(e for e in reversed(events) if e["type"] == "verdict")
    start = next(e for e in events if e["type"] == "start")
    code = best_code(events)
    row: dict[str, Any] = {
        "case": case["id"],
        "expect": case["expect"],
        "verified": verdict["verified"],
        "correct": verdict["verified"] == (case["expect"] == "verified"),
        "checks": f"{verdict['matched']}/{verdict['total']}",
        "seconds": verdict["seconds"],
        "model_seconds": verdict["model_seconds"],
        "turns": verdict["turns"],
        "attempts": verdict["attempts"],
        "completion_tokens": verdict["completion_tokens"],
        "served_models": verdict.get("served_models", {}),
        "model": start["model"],
        "reason": verdict["reason"],
    }
    first_ok = next(
        (e.get("t", verdict["seconds"]) for e in events if e["type"] == "attempt" and attempt_verified(e)),
        None,
    )
    row["seconds_to_verified"] = first_ok if verdict["verified"] else None
    model_events = [e for e in events if e["type"] == "model"]
    toks = sum(e["completion_tokens"] for e in model_events)
    gen = sum(max(1e-9, e["seconds"] - e["ttft"]) for e in model_events)
    row["tokens_per_second"] = round(toks / gen, 1) if gen and toks else 0.0
    if code:
        (folder / "reader.py").write_text(code, encoding="utf-8", newline="\n")
    if code and (CASES / "reference" / f"{case['id']}.npz").exists():
        _, main, sib = load_reference(case["id"])
        files = [CASES / case["file"]] + ([CASES / case["sibling"]] if case.get("sibling") else [])
        result = run_reader(code, files, timeout=60)
        outs = result.outputs if result.outputs else [None] * len(files)
        row["hidden"] = score_file(main, outs[0]).to_json()
        if case.get("sibling"):
            row["sibling"] = score_file(sib, outs[1] if len(outs) > 1 else None).to_json()
            row["sibling_error"] = (result.errors[1] if len(result.errors) > 1 else result.error)[-300:]
    return row


def write_results(label: str, rows: list[dict[str, Any]], meta: dict[str, Any]) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"{label}.json").write_text(json.dumps({"meta": meta, "rows": rows}, indent=2), encoding="utf-8")
    lines = [
        f"# Case set results: {label}",
        "",
        f"Model: `{meta['model']}` · budget {meta['budget_s']} s per file · run {meta['finished']}",
        "",
        "| Case | Expected | Verdict | Checks | Hidden values | Sibling file | Time | Turns | Readers | tok/s |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        hidden = r.get("hidden")
        sib = r.get("sibling")
        hv = f"{hidden['matched']:,}/{hidden['values']:,}" if hidden else "-"
        sv = f"{sib['matched']:,}/{sib['values']:,}" if sib else "-"
        verdict = "verified" if r["verified"] else "cannot verify"
        mark = "" if r["correct"] else " (wrong)"
        lines.append(
            f"| `{r['case']}` | {r['expect'].replace('_', ' ')} | {verdict}{mark} | {r['checks']} | {hv} | "
            f"{sv} | {r['seconds']:.0f} s | {r['turns']} | {r['attempts']} | {r['tokens_per_second']:.0f} |"
        )
    real = [r for r in rows if r["expect"] == "verified"]
    controls = [r for r in rows if r["expect"] != "verified"]
    lines += [
        "",
        f"Verified: {sum(r['verified'] for r in real)} of {len(real)} files. "
        f"Controls ending in cannot verify: {sum(not r['verified'] for r in controls)} of {len(controls)}.",
    ]
    (RESULTS / f"{label}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--model", default=None)
    ap.add_argument("--budget", type=float, default=180.0)
    ap.add_argument("--max-turns", type=int, default=150)
    ap.add_argument("--cases", default="")
    ap.add_argument("--parallel", type=int, default=3)
    ap.add_argument("--key-env", default="READBACK_API_KEY")
    ap.add_argument("--rescore", action="store_true")
    ap.add_argument("--effort", default=None, help="reasoning effort: low, medium or high")
    ap.add_argument("--no-ksy", action="store_true")
    ap.add_argument("--think", type=int, default=4000, help="reasoning budget, in tokens, for turns that think")
    ap.add_argument("--one-shot", action="store_true", help="baseline: one answer, no feedback")
    ap.add_argument("--lanes", type=int, default=1, help="independent attempts racing on each file")
    ap.add_argument("--blind", action="store_true", help="no file name and no hints: only the bytes and the values")
    args = ap.parse_args()
    only = [c for c in args.cases.split(",") if c] or None
    cases = load_cases(only)
    started = time.time()
    if args.rescore:
        rows = [score_case(c, RUNS / args.label / c["id"]) for c in cases if (RUNS / args.label / c["id"]).exists()]
        prev_path = RESULTS / f"{args.label}.json"
        prev = (
            json.loads(prev_path.read_text(encoding="utf-8"))["meta"]
            if prev_path.exists()
            else {
                "model": args.model or "auto",
                "effort": args.effort,
                "think_tokens": args.think,
                "budget_s": args.budget,
                "cases": len(rows),
                "finished": "rescored",
            }
        )
        write_results(args.label, rows, prev)
        return
    key = os.environ.get(args.key_env)
    if not key:
        sys.exit(f"set {args.key_env}")
    endpoint = Endpoint(api_key=key, model=args.model or "auto", label=args.label, reasoning_effort=args.effort)
    budget = Budget(seconds=args.budget, max_turns=args.max_turns)
    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        if args.one_shot:
            rows = list(pool.map(lambda c: run_one_shot(c, endpoint, args.label, args.think), cases))
        else:
            rows = list(
                pool.map(
                    lambda c: run_case(
                        c, endpoint, budget, args.label, not args.no_ksy, args.think, args.lanes, args.blind
                    ),
                    cases,
                )
            )
    meta = {
        "model": endpoint.model,
        "budget_s": args.budget,
        "cases": len(rows),
        "finished": datetime.now(UTC).isoformat(timespec="seconds"),
        "wall_seconds": round(time.time() - started),
    }
    write_results(args.label, rows, meta)
    print((RESULTS / f"{args.label}.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
