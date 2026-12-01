#!/usr/bin/env python3
"""Put the title's credit line into the bottom 8 lines of assets/splash.txt.

    python3 tools/credit.py            # rewrite assets/splash.txt in place (safe to run again)

The title screen shows the picture's last CREDIT_LINES lines under its two text rows (src/main.s, build_title_dl), so what is
drawn there is the bottom of the title: the credit. The text is drawn as pixels, centred, in the picture's navy, with the
3x5 letters of assets/font.txt (B and J, which the font does not have because those ids are the blade hazard's, and the
comma are drawn here). tools/make_splash.py calls this too, so converting the picture again keeps the credit.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_assets as ba  # noqa: E402

CREDIT = "BRIAN JONES 2026, HOMAGE TO RON ROSEN 1982"
CREDIT_LINES = 8            # the bottom of the picture that is shown below the text rows (CREDIT_LINES in src/main.s)
INK = 2                     # pixel value 2 is COLPF1: the navy of the title's text
SPACE = 2                   # pixels of a space (and a letter's own gap of 1 on each side of it)

EXTRA = {                   # the characters assets/font.txt does not have: rows of '#' and '.'
    "B": ["##.", "#.#", "##.", "#.#", "##."],
    "J": ["..#", "..#", "..#", "#.#", ".#."],
    ",": ["..", "..", "..", ".#", "#."],
}


def glyphs() -> dict[str, list[str]]:
    font = {g["char"]: g["rows"] for g in ba.parse_font(ROOT / "assets" / "font.txt")}
    return {**font, **EXTRA}


def layout(text: str, font: dict[str, list[str]]) -> list[tuple[int, list[str]]]:
    """(x, rows) of every drawn character of ``text``, centred in the picture's width."""
    out, x = [], 0
    for ch in text:
        if ch == " ":
            x += SPACE
            continue
        if ch not in font:
            raise ba.AssetError(f"the credit has {ch!r}, which has no 3x5 glyph")
        out.append((x, font[ch]))
        x += len(font[ch][0]) + 1
    width = x - 1
    if width > ba.SPLASH_W:
        raise ba.AssetError(f"the credit is {width} pixels wide: the picture has {ba.SPLASH_W}")
    left = (ba.SPLASH_W - width) // 2
    return [(left + x, rows) for x, rows in out]


def stamp(bitmap: list[list[int]], text: str = CREDIT) -> list[list[int]]:
    """The bitmap with its bottom CREDIT_LINES cleared to the background and the credit drawn in them."""
    bitmap = [list(row) for row in bitmap]
    top = len(bitmap) - CREDIT_LINES
    for y in range(top, len(bitmap)):
        bitmap[y] = [0] * ba.SPLASH_W
    y0 = top + (CREDIT_LINES - 5) // 2         # 5 rows of letters, the spare line above them
    for x0, rows in layout(text, glyphs()):
        for dy, row in enumerate(rows):
            for dx, c in enumerate(row):
                if c == "#":
                    bitmap[y0 + dy][x0 + dx] = INK
    return bitmap


def main() -> int:
    path = ROOT / "assets" / "splash.txt"
    text = path.read_text()
    kept = [ln for ln in text.splitlines() if ln.startswith("#")]
    bitmap = ba.parse_splash(path)
    out = stamp(bitmap)
    rows = ["".join(map(str, row)) for row in out]
    path.write_text("\n".join(kept + rows) + "\n")
    print(f"{path}: credit stamped into the bottom {CREDIT_LINES} lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
