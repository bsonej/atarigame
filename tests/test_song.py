"""Tests for tools/build_song.py: the title song is cut to what can be heard before the attract run starts."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_song as bs  # noqa: E402

BASE = bs.MODULE_AT


def tables(m: bytes) -> tuple[list[int], list[int], int]:
    """(instrument pointers, track pointers, the address of the song) of a module at BASE."""
    w = lambda o: m[o] | m[o + 1] << 8
    n = (w(0x0C) - w(0x0A))
    inst = [w(o) for o in range(0x10, 0x32, 2)]
    tracks = [m[w(0x0A) - BASE + i] | m[w(0x0C) - BASE + i] << 8 for i in range(n)]
    return inst, tracks, w(0x0E)


def track_len(m: bytes, tracks: list[int], song: int, t: int) -> bytes:
    starts = sorted({a for a in tracks if a} | {song})
    a = tracks[t]
    return m[a - BASE:starts[starts.index(a) + 1] - BASE]


@unittest.skipUnless(bs.SAP.exists(), "the song's SAP file is missing")
class Trim(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.full = bs.full_module()
        cls.small = bs.trim_module(cls.full)

    def test_it_is_a_fraction_of_the_song(self) -> None:
        self.assertLess(len(self.small), len(self.full) // 3)

    def test_the_header_is_kept(self) -> None:
        self.assertEqual(self.small[:8], self.full[:8])

    def test_the_kept_lines_last_at_least_the_title_time(self) -> None:
        _, _, song = tables(self.small)
        lines = (len(self.small) - (song - BASE)) // 4 - 1       # the last 4 bytes are the jump
        self.assertGreaterEqual(lines * bs.song_frames(self.full), bs.TITLE_SECS * bs.SLOWEST_FPS)
        self.assertLess((lines - 1) * bs.song_frames(self.full), bs.TITLE_SECS * bs.SLOWEST_FPS, "a whole line more than needed")

    def test_the_song_ends_with_a_jump_to_its_first_line(self) -> None:
        _, _, song = tables(self.small)
        self.assertEqual(self.small[-4:-2], b"\xFE\x00")
        self.assertEqual(self.small[-2] | self.small[-1] << 8, song)

    def test_the_lines_are_the_first_lines_of_the_song(self) -> None:
        _, _, song_new = tables(self.small)
        _, _, song_old = tables(self.full)
        n = (len(self.small) - (song_new - BASE) - 4) // 4
        self.assertEqual(self.small[song_new - BASE:song_new - BASE + 4 * n], self.full[song_old - BASE:song_old - BASE + 4 * n])

    def test_every_track_a_kept_line_plays_is_the_same_bytes_as_in_the_whole_song(self) -> None:
        inst_s, tracks_s, song_s = tables(self.small)
        inst_f, tracks_f, song_f = tables(self.full)
        n = (len(self.small) - (song_s - BASE) - 4) // 4
        used = {t for i in range(n) for t in self.small[song_s - BASE + 4 * i:song_s - BASE + 4 * i + 4] if t != 0xFF}
        self.assertTrue(used)
        for t in used:
            self.assertTrue(tracks_s[t], f"track {t:02X} is missing")
            self.assertEqual(track_len(self.small, tracks_s, song_s, t), track_len(self.full, tracks_f, song_f, t), f"track {t:02X}")
        for t, a in enumerate(tracks_s):
            if t not in used:
                self.assertEqual(a, 0, f"track {t:02X} is kept but never played")

    def test_every_instrument_is_the_same_bytes_as_in_the_whole_song(self) -> None:
        inst_s, tracks_s, _ = tables(self.small)
        inst_f, tracks_f, _ = tables(self.full)
        self.assertEqual([bool(a) for a in inst_s], [bool(a) for a in inst_f])
        lo_s, lo_f = min(a for a in inst_s if a), min(a for a in inst_f if a)
        end_s, end_f = min(a for a in tracks_s if a), min(a for a in tracks_f if a)   # the instruments run up to the first track
        self.assertEqual(self.small[lo_s - BASE:end_s - BASE], self.full[lo_f - BASE:end_f - BASE])
        for a, b in zip(inst_s, inst_f):
            self.assertEqual(a - lo_s if a else None, b - lo_f if b else None, "an instrument moved relative to the others")

    def test_every_pointer_is_inside_the_module(self) -> None:
        inst, tracks, song = tables(self.small)
        for a in [*inst, *tracks, song]:
            self.assertTrue(a == 0 or BASE <= a < BASE + len(self.small), hex(a))

    def test_a_song_that_would_loop_before_the_title_ends_is_not_trimmed(self) -> None:
        with self.assertRaises(SystemExit):
            bs.trim_module(self.full, seconds=1000)


if __name__ == "__main__":
    unittest.main()
