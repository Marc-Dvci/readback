"""Draw docs/results.png from eval/results: files verified within each number of seconds, standard and Ultra-fast.

    python scripts/figure_results.py

Reads eval/results/compare-standard-ultrafast.json and eval/results/one-shot.json, writes an SVG page and renders it
at 2x with Playwright (white ground, about 850 px wide, labels on the lines).
"""

from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval" / "results"
OUT = ROOT / "docs" / "results.png"
BLUE, ORANGE, INK, MUTED, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"
W, H = 860, 430
L, R, T, B = 64, 190, 64, 56


def step_path(curve: list[list[float]], x, y) -> str:  # type: ignore[no-untyped-def]
    pts = []
    prev = None
    for s, n in curve:
        if prev is not None and n != prev:
            pts.append(f"L{x(s):.1f},{y(prev):.1f}")
        pts.append(f"{'M' if not pts else 'L'}{x(s):.1f},{y(n):.1f}")
        prev = n
    return " ".join(pts)


def main() -> None:
    cmp_ = json.loads((RESULTS / "compare-standard-ultrafast.json").read_text(encoding="utf-8"))
    std, uf = cmp_["a"], cmp_["b"]
    one = json.loads((RESULTS / "one-shot.json").read_text(encoding="utf-8"))
    one_shot = sum(1 for r in one["rows"] if r["expect"] == "verified" and r["verified"])
    files = uf["files"]
    budget = uf["budget_s"]

    # Every second, so the steps land where each file was verified.
    def dense(rows: list[dict[str, object]]) -> list[list[float]]:
        times = sorted(float(r["seconds"]) for r in rows if r.get("verified") and r.get("seconds") is not None)
        return [[float(s), float(sum(1 for t in times if t <= s))] for s in range(0, int(budget) + 1)]

    curve_uf = dense(list(uf["per_file"].values()))
    curve_std = dense(list(std["per_file"].values()))

    def x(s: float) -> float:
        return L + (W - L - R) * s / budget

    def y(n: float) -> float:
        return T + (H - T - B) * (1 - n / files)

    grid = "".join(
        f'<line x1="{L}" x2="{W - R}" y1="{y(n):.1f}" y2="{y(n):.1f}" stroke="{GRID}"/>'
        f'<text x="{L - 12}" y="{y(n) + 5:.1f}" text-anchor="end" fill="{MUTED}">{n}</text>'
        for n in range(0, files + 1, 3)
    )
    xt = "".join(
        f'<text x="{x(s):.1f}" y="{H - B + 24}" text-anchor="middle" fill="{MUTED}">{s} s</text>'
        for s in range(0, int(budget) + 1, 60)
    )
    end_uf, end_std = curve_uf[-1][1], curve_std[-1][1]
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"
  font-family="Segoe UI, Helvetica, Arial, sans-serif" font-size="14">
  <rect width="{W}" height="{H}" fill="#ffffff"/>
  <text x="{L}" y="26" font-size="17" font-weight="600" fill="{INK}">Files verified within the time budget, of {files}</text>
  <text x="{L}" y="47" fill="{MUTED}">Same model weights (DeepSeek V4.1 Flash 1017), same case set, one value kept back from the model</text>
  {grid}{xt}
  <line x1="{L}" x2="{W - R}" y1="{y(one_shot):.1f}" y2="{y(one_shot):.1f}" stroke="{MUTED}" stroke-width="1.5"
    stroke-dasharray="5 5"/>
  <text x="{W - R + 10}" y="{y(one_shot) + 5:.1f}" fill="{MUTED}">One answer, no loop: {one_shot}</text>
  <path d="{step_path(curve_std, x, y)}" fill="none" stroke="{ORANGE}" stroke-width="2.5" stroke-linejoin="round"/>
  <path d="{step_path(curve_uf, x, y)}" fill="none" stroke="{BLUE}" stroke-width="2.5" stroke-linejoin="round"/>
  <text x="{W - R + 10}" y="{y(end_uf) + 5:.1f}" fill="{INK}" font-weight="600">Ultra-fast: {end_uf:.0f}</text>
  <text x="{W - R + 10}" y="{y(end_std) + 5:.1f}" fill="{INK}" font-weight="600">Standard: {end_std:.0f}</text>
  <circle cx="{W - R}" cy="{y(end_uf):.1f}" r="4" fill="{BLUE}"/>
  <circle cx="{W - R}" cy="{y(end_std):.1f}" r="4" fill="{ORANGE}"/>
</svg>"""
    page = f"<html><body style='margin:0;background:#fff'>{svg}</body></html>"
    (ROOT / "docs" / "results.svg").write_text(svg, encoding="utf-8", newline="\n")
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=2)
        pg.set_content(page)
        pg.screenshot(path=str(OUT), clip={"x": 0, "y": 0, "width": W, "height": H})
        b.close()
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
