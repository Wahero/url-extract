"""Render the four production card styles from sample-card.json.

Usage: python prototypes/training-card/render_styles.py
Writes rendered/A.html … D.html for visual comparison.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from url_extract import card_builder as cb  # noqa: E402


def main() -> int:
    here = Path(__file__).resolve().parent
    content = json.loads((here / "sample-card.json").read_text(encoding="utf-8"))
    out = here / "rendered"
    out.mkdir(exist_ok=True)
    for style, name in (("A", "editorial"), ("B", "coach"), ("C", "notebook"), ("D", "swiss")):
        html = cb.render_card_html(content, style=style)
        path = out / f"{style}.html"
        path.write_text(html, encoding="utf-8")
        print(f"{style} {name}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
