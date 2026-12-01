"""Tests for tools/credit.py: the credit line in the bottom of the title bitmap."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_assets as ba  # noqa: E402
import credit  # noqa: E402


class Credit(unittest.TestCase):
    def test_every_character_of_the_credit_has_a_glyph(self) -> None:
        font = credit.glyphs()
        for ch in credit.CREDIT:
            self.assertTrue(ch == " " or ch in font, ch)

    def test_the_credit_fits_with_a_margin_and_is_centred(self) -> None:
        placed = credit.layout(credit.CREDIT, credit.glyphs())
        left = placed[0][0]
        right = placed[-1][0] + len(placed[-1][1][0])
        self.assertGreaterEqual(left, 2)
        self.assertLessEqual(abs(left - (ba.SPLASH_W - right)), 1)

    def test_a_credit_too_wide_for_the_picture_is_an_error(self) -> None:
        with self.assertRaises(ba.AssetError):
            credit.layout("W" * 41, credit.glyphs())

    def test_stamp_only_touches_the_bottom_lines_and_draws_in_the_ink(self) -> None:
        bitmap = [[1] * ba.SPLASH_W for _ in range(ba.SPLASH_H)]
        out = credit.stamp(bitmap)
        top = ba.SPLASH_H - credit.CREDIT_LINES
        self.assertEqual(out[:top], bitmap[:top])
        self.assertEqual({v for row in out[top:] for v in row}, {0, credit.INK})
        self.assertTrue(any(credit.INK in row for row in out[top:]))
        self.assertEqual(credit.stamp(out), out, "stamping twice changes nothing")

    def test_the_text_is_five_lines_tall_with_a_blank_line_above_and_two_below(self) -> None:
        out = credit.stamp([[0] * ba.SPLASH_W for _ in range(ba.SPLASH_H)])
        lit = [y for y, row in enumerate(out) if credit.INK in row]
        self.assertEqual(lit[-1] - lit[0] + 1, 5)
        self.assertEqual(lit[0], ba.SPLASH_H - credit.CREDIT_LINES + 1)

    def test_the_shipped_splash_has_the_credit_in_it(self) -> None:
        bitmap = ba.parse_splash(ROOT / "assets" / "splash.txt")
        self.assertEqual(credit.stamp(bitmap)[-credit.CREDIT_LINES:], bitmap[-credit.CREDIT_LINES:],
                         "run `python3 tools/credit.py`")

    def test_the_game_shows_as_many_lines_under_its_text_as_the_tool_writes(self) -> None:
        main = (ROOT / "src" / "main.s").read_text()
        self.assertRegex(main, rf"(?m)^CREDIT_LINES = {credit.CREDIT_LINES}\b")


if __name__ == "__main__":
    unittest.main()
