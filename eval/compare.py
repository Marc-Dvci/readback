"""Compare two evaluation runs of the same case set, for example standard and Ultra-fast at the same time budget.

    python -m eval.compare standard ultrafast

Reads eval/results/<label>.json for both labels and writes eval/results/compare-<a>-<b>.md and .json: files verified,
the time each took, hidden values reproduced, model turns and speed, and how many files were verified within each
number of seconds.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval" / "results"


def load(label: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((RESULTS / f"{label}.json").read_text(encoding="utf-8"))
    return data


def verified_within(rows: list[dict[str, Any]], seconds: float) -> int:
    return sum(
        1
        for r in rows
        if r["verified"] and r.get("seconds_to_verified") is not None and r["seconds_to_verified"] <= seconds
    )


def summary(label: str, data: dict[str, Any]) -> dict[str, Any]:
    rows = [r for r in data["rows"] if r["expect"] == "verified"]
    controls = [r for r in data["rows"] if r["expect"] != "verified"]
    hidden = sum(r["hidden"]["matched"] for r in rows if r.get("hidden"))
    hidden_total = sum(r["hidden"]["values"] for r in rows if r.get("hidden"))
    turns = sum(r["turns"] for r in rows)
    tps = [r["tokens_per_second"] for r in rows if r["tokens_per_second"]]
    return {
        "label": label,
        "model": data["meta"]["model"],
        "budget_s": data["meta"]["budget_s"],
        "files": len(rows),
        "verified": sum(r["verified"] for r in rows),
        "controls_held": sum(not r["verified"] for r in controls),
        "controls": len(controls),
        "hidden_matched_in_verified": sum(r["hidden"]["matched"] for r in rows if r["verified"] and r.get("hidden")),
        "hidden_matched": hidden,
        "hidden_total": hidden_total,
        "turns": turns,
        "median_tps": sorted(tps)[len(tps) // 2] if tps else 0,
        "curve": [[s, verified_within(rows, s)] for s in range(0, int(data["meta"]["budget_s"]) + 1, 5)],
        "per_file": {
            r["case"]: {"verified": r["verified"], "seconds": r.get("seconds_to_verified"), "turns": r["turns"]}
            for r in rows
        },
    }


def main() -> None:
    a, b = sys.argv[1], sys.argv[2]
    sa, sb = summary(a, load(a)), summary(b, load(b))
    lines = [
        f"# Same case set, same budget: {a} and {b}",
        "",
        f"| | {a} | {b} |",
        "|---|---|---|",
        f"| Model | `{sa['model']}` | `{sb['model']}` |",
        f"| Budget per file | {sa['budget_s']:.0f} s | {sb['budget_s']:.0f} s |",
        f"| Files verified | **{sa['verified']} of {sa['files']}** | **{sb['verified']} of {sb['files']}** |",
        f"| Controls ending in cannot verify | {sa['controls_held']} of {sa['controls']} | "
        f"{sb['controls_held']} of {sb['controls']} |",
        f"| Hidden values reproduced | {sa['hidden_matched']:,} of {sa['hidden_total']:,} | "
        f"{sb['hidden_matched']:,} of {sb['hidden_total']:,} |",
        f"| Model turns, all files | {sa['turns']} | {sb['turns']} |",
        f"| Median output speed | {sa['median_tps']:.0f} tokens/s | {sb['median_tps']:.0f} tokens/s |",
        "",
        "| File | " + a + " | " + b + " |",
        "|---|---|---|",
    ]
    for case in sa["per_file"]:
        fa, fb = sa["per_file"][case], sb["per_file"].get(case, {})

        def cell(f: dict[str, Any]) -> str:
            if not f:
                return "-"
            return f"verified in {f['seconds']:.0f} s" if f.get("verified") else f"not verified ({f['turns']} turns)"

        lines.append(f"| `{case}` | {cell(fa)} | {cell(fb)} |")
    lines += ["", "Files verified within each budget (seconds: " + a + ", " + b + "):", ""]
    lines.append(
        " · ".join(f"{s} s: {x}/{y}" for (s, x), (_, y) in zip(sa["curve"], sb["curve"], strict=True) if s % 30 == 0)
    )
    out = RESULTS / f"compare-{a}-{b}"
    out.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps({"a": sa, "b": sb}, indent=2), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
