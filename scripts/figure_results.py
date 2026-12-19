"""Draw docs/results.png from eval/results/readback.json: the product run, as shipped.

    python scripts/figure_results.py

One bar per real file: the seconds until a reader reproduced every value, including the one kept back from the
model. Below, the three controls, which must end in cannot verify. Writes an SVG page and renders it at 2x with
Playwright (white ground, about 860 px wide, labels on the bars).
"""

from __future__ import annotations

import json
from html import escape
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval" / "results"
OUT = ROOT / "docs" / "results.png"
BLUE, INK, MUTED, GRID, GRAY = "#257de0", "#191919", "#666666", "#e6e6e6", "#9a9a9a"
NAMES = {
    "dbase-countries": ("Country table", "dBase III"),
    "mitbih-212": ("ECG record", "MIT-BIH format 212"),
    "chemstation-fid-2019": ("GC run, 2019", "Agilent ChemStation"),
    "spc-ftir": ("FT-IR spectrum", "Galactic SPC"),
    "abf1-4ch": ("Patch clamp, 4 channels", "Axon ABF 1.8"),
    "spc-raman": ("Raman spectrum", "Galactic SPC"),
    "abf2-ramp": ("Current-clamp ramp", "Axon ABF 2.6"),
    "chemstation-dad-2006": ("HPLC run, 2006", "Agilent ChemStation"),
    "chemstation-adc-2018": ("HPLC run, 2018", "Agilent ChemStation"),
    "control-noise": ("Random bytes", "control"),
    "control-truncated": ("Truncated file", "control"),
    "control-mismatch": ("Wrong file for the values", "control"),
}
W = 860
L, R, T = 330, 60, 100
ROW = 30


def main() -> None:
    res = json.loads((RESULTS / "readback.json").read_text(encoding="utf-8"))
    budget = float(res.get("budget_s", 180))
    real = sorted(
        (r for r in res["rows"] if r["expect"] == "verified"),
        key=lambda r: (not r["verified"], r.get("seconds_to_verified") or budget),
    )
    controls = [r for r in res["rows"] if r["expect"] != "verified"]
    verified = sum(1 for r in real if r["verified"])
    refused = sum(1 for r in controls if not r["verified"])

    def x(s: float) -> float:
        return L + (W - L - R) * s / budget

    def label(case: str, y: float) -> str:
        name, fmt = NAMES.get(case, (case, ""))
        return (
            f'<text x="{L - 14}" y="{y + 15}" text-anchor="end" fill="{INK}">{escape(name)}'
            f'<tspan fill="{MUTED}">&#160;&#160;{escape(fmt)}</tspan></text>'
        )

    parts: list[str] = []
    y = T
    for r in real:
        parts.append(label(r["case"], y))
        if r["verified"]:
            s = float(r["seconds_to_verified"])
            w = max(4.0, x(s) - L)
            parts.append(f'<rect x="{L}" y="{y + 5}" width="{w:.1f}" height="{ROW - 10}" rx="4" fill="{BLUE}"/>')
            parts.append(f'<text x="{L + w + 8:.1f}" y="{y + 15}" fill="{INK}">{s:.0f} s</text>')
        else:
            parts.append(f'<text x="{L}" y="{y + 15}" fill="{MUTED}">not verified in {budget:.0f} s</text>')
        y += ROW
    grid_bottom = y
    y += 48
    parts.append(f'<line x1="20" x2="{W - 20}" y1="{y - 12}" y2="{y - 12}" stroke="{GRID}"/>')
    for r in controls:
        parts.append(label(r["case"], y))
        cx, cy = L + 7, y + 11
        parts.append(
            f'<path d="M{cx - 5},{cy - 5} L{cx + 5},{cy + 5} M{cx + 5},{cy - 5} L{cx - 5},{cy + 5}" '
            f'stroke="{GRAY}" stroke-width="2" stroke-linecap="round"/>'
        )
        text = "cannot verify, as it should" if not r["verified"] else "verified: a false positive"
        parts.append(f'<text x="{L + 22}" y="{y + 15}" fill="{MUTED}">{text}</text>')
        y += ROW
    ticks = "".join(
        f'<line x1="{x(s):.1f}" x2="{x(s):.1f}" y1="{T}" y2="{grid_bottom}" stroke="{GRID}"/>'
        f'<text x="{x(s):.1f}" y="{grid_bottom + 16}" text-anchor="middle" fill="{MUTED}">{s} s</text>'
        for s in range(0, int(budget) + 1, 60)
    )
    H = y + 14
    title = f"As shipped: {verified} of {len(real)} files verified, {refused} of {len(controls)} controls refused"
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"
  font-family="Segoe UI, Helvetica, Arial, sans-serif" font-size="14">
  <rect width="{W}" height="{H}" fill="#ffffff"/>
  <text x="20" y="30" font-size="17" font-weight="600" fill="{INK}">{escape(title)}</text>
  <text x="20" y="54" fill="{MUTED}">Seconds to a reader that reproduces every value, including one kept back from the model.</text>
  <text x="20" y="74" fill="{MUTED}">Two racing attempts on Fireworks Ultra-fast, {budget:.0f} s per file.</text>
  {ticks}
  {"".join(parts)}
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
