"""Builds docs/evidence/S4/S4-T5-convergence.ipynb (S4-T5) with its outputs already filled in.

Run from the CRQ folder:  .venv/bin/python docs/build_convergence_notebook.py
No Jupyter or matplotlib needed (₹0, nothing new to install): the charts are plain SVG drawn by
svg_chart below. The notebook's code cells are the same code, so it can also be re-run in Jupyter.
No database and no internet are used: the reference cases are fixed inputs.
"""
import inspect
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.risk.convergence import REFERENCE_CASES, SIZES, format_inr, study  # noqa: E402

OUT = ROOT / "docs" / "evidence" / "S4" / "S4-T5-convergence.ipynb"


def svg_chart(rows, expected=None, title=""):
    """ALE (line) with its ± band for each number of simulated years (log scale); dashed line = hand-checked answer."""
    width, height, left, right, top, bottom = 640, 300, 80, 20, 36, 46
    lows = [r["ale"] - r["ale_error"] for r in rows] + ([expected] if expected else [])
    highs = [r["ale"] + r["ale_error"] for r in rows] + ([expected] if expected else [])
    y_min, y_max = min(lows), max(highs)
    pad = (y_max - y_min) * 0.08 or 1
    y_min, y_max = max(0, y_min - pad), y_max + pad
    x_min, x_max = math.log10(rows[0]["years"]), math.log10(rows[-1]["years"])

    def x(years):
        return left + (math.log10(years) - x_min) / (x_max - x_min) * (width - left - right)

    def y(value):
        return top + (y_max - value) / (y_max - y_min) * (height - top - bottom)

    band = [(x(r["years"]), y(r["ale"] + r["ale_error"])) for r in rows]
    band += [(x(r["years"]), y(r["ale"] - r["ale_error"])) for r in reversed(rows)]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" font-family="sans-serif" font-size="11">',
             f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
             f'<text x="{left}" y="20" font-size="13" font-weight="600" fill="#151a21">{title}</text>']
    for i in range(5):
        value = y_min + (y_max - y_min) * i / 4
        parts.append(f'<line x1="{left}" x2="{width - right}" y1="{y(value):.1f}" y2="{y(value):.1f}" stroke="#e2e5ea"/>')
        parts.append(f'<text x="{left - 6}" y="{y(value) + 4:.1f}" text-anchor="end" fill="#586170">₹{value / 1e5:.2f} L</text>')
    for r in rows:
        parts.append(f'<text x="{x(r["years"]):.1f}" y="{height - bottom + 16}" text-anchor="middle" fill="#586170">{r["years"]:,}</text>')
    parts.append(f'<text x="{(left + width - right) / 2}" y="{height - 8}" text-anchor="middle" fill="#586170">simulated years (log scale)</text>')
    parts.append('<polygon points="' + " ".join(f"{px:.1f},{py:.1f}" for px, py in band) + '" fill="rgba(43,89,195,0.15)"/>')
    parts.append('<polyline fill="none" stroke="#2b59c3" stroke-width="2" points="'
                 + " ".join(f'{x(r["years"]):.1f},{y(r["ale"]):.1f}' for r in rows) + '"/>')
    parts += [f'<circle cx="{x(r["years"]):.1f}" cy="{y(r["ale"]):.1f}" r="3" fill="#2b59c3"/>' for r in rows]
    if expected:
        parts.append(f'<line x1="{left}" x2="{width - right}" y1="{y(expected):.1f}" y2="{y(expected):.1f}" '
                     'stroke="#1d7f53" stroke-width="1.5" stroke-dasharray="6 4"/>')
        parts.append(f'<text x="{left + 6}" y="{y(expected) - 5:.1f}" fill="#1d7f53">hand-checked answer</text>')
    parts.append("</svg>")
    return "".join(parts)


def table(rows, expected):
    lines = ["| Simulated years | ALE ± error (95%) | Exact ALE (₹) | ± (₹) |" + (" Off from hand answer |" if expected else ""),
             "|---|---|---|---|" + ("---|" if expected else "")]
    for r in rows:
        line = f'| {r["years"]:,} | {format_inr(r["ale"], r["ale_error"])} | {r["ale"]:,.0f} | {r["ale_error"]:,.0f} |'
        if expected:
            line += f' {(r["ale"] - expected) / expected:+.2%} |'
        lines.append(line)
    return "\n".join(lines)


CELLS = []


def markdown(text):
    CELLS.append({"cell_type": "markdown", "metadata": {}, "source": text.strip("\n").splitlines(keepends=True)})


def code(source, outputs):
    CELLS.append({"cell_type": "code", "execution_count": len([c for c in CELLS if c["cell_type"] == "code"]) + 1,
                  "metadata": {}, "source": source.strip("\n").splitlines(keepends=True), "outputs": outputs})


def build():
    curves = study()
    markdown("""
# S4-T5 · Convergence and ± error

CRQ plays out many possible years at random (Monte Carlo). With few years the average wobbles; with more it settles.
This notebook runs three **reference cases** with 1,000 → 100,000 simulated years and shows:

- the curve **flattens** as the number of years grows,
- the **± error** (95%: `1.96 × standard deviation / √years`) shrinks about √10 ≈ 3.2× from 10,000 to 100,000 years,
- for the two cases with an exact answer worked out **by hand**, the engine lands on it within its ±.

Built by `docs/build_convergence_notebook.py` (no Jupyter or matplotlib needed; charts are plain SVG). Seed 1, no database, no internet.
""")
    code(f"""
import sys; sys.path.insert(0, '../../..')   # the CRQ folder, when opened from docs/evidence/S4
from app.risk.convergence import REFERENCE_CASES, SIZES, format_inr, study
curves = study()   # {{case: [{{'years', 'ale', 'ale_error'}}, ...]}}
SIZES
""", [{"output_type": "execute_result", "execution_count": 1, "metadata": {}, "data": {"text/plain": [repr(SIZES)]}}])
    code(inspect.getsource(svg_chart), [])
    for key, case in REFERENCE_CASES.items():
        expected = case["expected"]
        note = f"**Hand-checked answer:** {format_inr(expected)} (₹{expected:,.0f})." if expected else "**No exact answer** for this mix; it must simply settle."
        markdown(f"## {case['title']}\n\n{note}\n\n{table(curves[key], expected)}")
        code(f"svg_chart(curves['{key}'], {expected!r}, {case['title']!r})",
             [{"output_type": "display_data", "metadata": {},
               "data": {"image/svg+xml": [svg_chart(curves[key], expected, case["title"])], "text/plain": ["<SVG chart>"]}}])
    lines = ["| Case | 10,000 years | 100,000 years | Error shrank by |", "|---|---|---|---|"]
    for key, rows in curves.items():
        small = next(r for r in rows if r["years"] == 10_000)
        big = next(r for r in rows if r["years"] == 100_000)
        lines.append(f'| {key} | {format_inr(small["ale"], small["ale_error"])} | {format_inr(big["ale"], big["ale_error"])} '
                     f'| {small["ale_error"] / big["ale_error"]:.1f}× |')
    markdown("## 10,000 vs 100,000 simulated years\n\n" + "\n".join(lines) + """

**Reading it:** in every case the 10,000-year answer and the 100,000-year answer overlap within their ± bands, and the
± is about 3× smaller with 10× more years (√10 ≈ 3.2). The dashboard uses 10,000 years (fast) and **shows the ±**, so nobody
reads false precision into it; a snapshot can use 100,000 years when a tighter number matters.

**Why "₹12,43,817" is misleading:** it claims precision to the rupee, but the simulation alone wobbles by thousands of
rupees from run to run (and the inputs are rougher still). "₹12.4 lakh ± 0.2 lakh" says honestly how sure we are.

These checks also run as tests: `.venv/bin/python -m pytest -v -k convergence`.
""")
    notebook = {"cells": CELLS, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                             "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
    for number, cell in enumerate(CELLS):
        cell["id"] = f"cell-{number}"
    OUT.write_text(json.dumps(notebook, indent=1, ensure_ascii=False) + "\n")
    return OUT


if __name__ == "__main__":
    print(f"wrote {build()}")
