"""Tests for the cartridge build (tools/mkcart.py, tools/cartboot.s, ``ca65 -D CART``).

The first group needs nothing built: it packs made-up files. The second checks the ROM that ``task build-cart`` made
(build/atarigame.car) and is skipped if there is none. The last boots ``task build-cart-test``'s image in atari800 and
checks that every level comes out of its bank into $0700 intact.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_assets as ba  # noqa: E402
import mkcart  # noqa: E402
from mkcart import BANK, WINDOW  # noqa: E402

CAR = ROOT / "build" / "atarigame.car"
LABELS = ROOT / "build" / "cart" / "game.lbl"
TEST_CAR = ROOT / "build" / "atarigame-cart-test.car"
TEST_LABELS = ROOT / "build" / "cart-test" / "game.lbl"
LEVEL_BUF = 0x0700


def files(code: int = 0x3000, songp: int = 0x700, **extra: int) -> dict[str, bytes]:
    """Made-up program files of the given sizes: every byte tells which file (and where in it) it came from."""
    sizes = {"code.bin": code, "songp.bin": songp, "charset.bin": 1024, "song.bin": 0x1000, "splash.bin": 0x700, **extra}
    return {n: bytes((i * 37 + len(n)) & 0xFF for i in range(s)) for n, s in sizes.items()}


def replay(banks: list[bytearray], chunks: list[tuple[int, int, int, int]]) -> bytearray:
    """What the boot stub does: copy every chunk out of its bank into a 64 KB RAM."""
    ram = bytearray(0x10000)
    for bank, src, dst, n in chunks:
        ram[dst:dst + n] = banks[bank][src - WINDOW:src - WINDOW + n]
    return ram


class Plan(unittest.TestCase):
    def test_the_stub_copies_the_program_and_the_player_to_their_addresses(self) -> None:
        fs = files(code=0x3000, songp=0x700)
        banks, chunks = mkcart.plan(fs)
        ram = replay(banks, chunks)
        self.assertEqual(bytes(ram[0x2000:0x5000]), fs["code.bin"])
        self.assertEqual(bytes(ram[0x7800:0x7F00]), fs["songp.bin"])
        self.assertEqual(bytes(ram[0x6000:0x6400]), fs["charset.bin"])

    def test_a_program_longer_than_a_bank_is_split_across_banks(self) -> None:
        fs = files(code=0x2800)
        banks, chunks = mkcart.plan(fs)
        self.assertGreater(len([c for c in chunks if c[2] < 0x7000]), 1)
        self.assertEqual(bytes(replay(banks, chunks)[0x2000:0x4800]), fs["code.bin"])
        for _, src, _, n in chunks:
            self.assertLessEqual(src - WINDOW + n, BANK, "a chunk crosses the end of its bank")

    def test_the_home_bank_holds_the_song_and_the_picture_where_the_game_expects_them(self) -> None:
        fs = files()
        banks, _ = mkcart.plan(fs)
        home = banks[mkcart.HOME]
        self.assertEqual(bytes(home[mkcart.HOME_SONG:mkcart.HOME_SONG + 0x1000]), fs["song.bin"])
        self.assertEqual(bytes(home[mkcart.HOME_PACK:mkcart.HOME_PACK + 0x700]), fs["splash.bin"])

    def test_a_program_too_big_for_its_banks_is_an_error(self) -> None:
        with self.assertRaisesRegex(mkcart.CartError, "does not fit"):
            mkcart.plan(files(code=3 * BANK))

    def test_a_song_over_the_picture_is_an_error(self) -> None:
        with self.assertRaisesRegex(mkcart.CartError, "packed picture"):
            mkcart.plan(files(**{"song.bin": 0x1300}))

    def test_a_level_bank_over_8k_is_an_error(self) -> None:
        with self.assertRaisesRegex(mkcart.CartError, "does not fit bank"):
            mkcart.plan(files(**{"lvb0.bin": BANK + 1}))

    def test_the_levels_go_to_the_level_banks(self) -> None:
        banks, _ = mkcart.plan(files(**{"lvb0.bin": 100, "lvb3.bin": 7}))
        self.assertEqual(bytes(banks[5][:100]), files(**{"lvb0.bin": 100})["lvb0.bin"])
        self.assertEqual(len(bytes(banks[8][:7])), 7)
        self.assertEqual(bytes(banks[8][7:9]), b"\xff\xff")

    def test_header_has_the_type_and_the_sum_of_the_rom(self) -> None:
        rom = bytes(range(256)) * 4
        h = mkcart.header(rom)
        self.assertEqual(len(h), 16)
        self.assertEqual(h[:4], b"CART")
        self.assertEqual(int.from_bytes(h[4:8], "big"), mkcart.CAR_TYPE_ATMAX_128)
        self.assertEqual(int.from_bytes(h[8:12], "big"), sum(rom))


class Levels(unittest.TestCase):
    def test_every_level_of_the_real_assets_fits_and_none_is_split_between_banks(self) -> None:
        tiles = ba.parse_tiles(ROOT / "assets" / "tiles.txt")
        levels = ba.load_levels(ROOT / "assets", tiles)
        text = ba.render_levels_cart(levels)
        self.assertIn('.segment "LVB0"', text)
        for lv in levels:  # each level's labels are in one segment, between its name and its _end
            self.assertEqual(text.count(f"\n{lv['name']}:"), 1)
            self.assertEqual(text.count(f"\n{lv['name']}_end:"), 1)

    def test_a_level_over_a_bank_is_an_error(self) -> None:
        lv = {"name": "level1", "data": [1] * 960, "spawn": (1, 1), "items": 0, "pegs": [(0, 0, 0, 0, 0, 0)] * 50000,
              "blades": [], "slides": [], "buttons": [], "links": [], "gravs": [], "linked": set()}
        with self.assertRaises(ba.AssetError):
            ba.render_levels_cart([lv])

    def test_too_many_levels_for_the_banks_is_an_error(self) -> None:
        lv = {"data": [1] * 960, "spawn": (1, 1), "items": 0, "pegs": [(0, 0, 0, 0, 0, 0)] * 700,
              "blades": [], "slides": [], "buttons": [], "links": [], "gravs": [], "linked": set()}
        levels = [{**lv, "name": f"level{i}"} for i in range(1, 40)]  # 40 levels of about 4.4 KB
        with self.assertRaisesRegex(ba.AssetError, "level banks"):
            ba.render_levels_cart(levels)


@unittest.skipUnless(CAR.exists() and LABELS.exists() and shutil.which("ca65"), "run `task build-cart` first")
class Rom(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        raw = CAR.read_bytes()
        cls.header, cls.rom = raw[:16], raw[16:]
        cls.bank = [cls.rom[i * BANK:(i + 1) * BANK] for i in range(mkcart.BANKS)]

    def test_the_file_is_a_128k_atarimax_cartridge_with_the_right_checksum(self) -> None:
        self.assertEqual(len(self.rom), 128 * 1024)
        self.assertEqual(self.header, mkcart.header(self.rom))

    def test_the_boot_bank_is_at_both_ends_and_starts_the_cartridge(self) -> None:
        self.assertEqual(self.bank[0], self.bank[15])
        boot = self.bank[0]
        self.assertEqual(boot[0x1FFC], 0)              # cartridge present
        self.assertEqual(boot[0x1FFD], 4)              # ... and it starts itself (no DOS)
        run = boot[0x1FFA] | boot[0x1FFB] << 8
        init = boot[0x1FFE] | boot[0x1FFF] << 8
        self.assertTrue(WINDOW <= run < 0xBFFA, f"run address ${run:04X}")
        self.assertTrue(WINDOW <= init < 0xBFFA, f"init address ${init:04X}")

    def test_no_level_bank_has_an_unexpected_boot_header(self) -> None:
        # the OS looks at $BFFC/$BFFD of whatever bank is showing at power up: only the boot banks may look like a cartridge
        for i in range(1, 15):
            self.assertNotEqual(self.bank[i][0x1FFD], 4, f"bank {i} would also boot")


@unittest.skipUnless(TEST_CAR.exists() and TEST_LABELS.exists() and shutil.which("atari800"), "run `task build-cart-test` first")
class Emulator(unittest.TestCase):
    """Boots the cartridge in atari800 and walks every level through fetch_level."""

    SCRIPT = r"""
import json, sys
sys.path.insert(0, %(root)r)
from tools.headless import Game, CLEAR, SPAWN, PLAY, CLEAR_FRAMES
out = {}
with Game() as g:
    out["boot_mode"] = g.mode
    g.start_game()
    for index in range(%(count)d):
        g.poke("level", index)
        g.poke("lvlidx", (index - 1) & 255)
        g.poke("mode", CLEAR)
        g.poke("mtimer", CLEAR_FRAMES - 1)
        g.step()
        g.run_until(lambda g: g.mode == PLAY, limit=100, every=1)
        out[index] = [g.lvlidx, g.px, g.py, g.left, g.mem(%(buf)d, %(size)d).hex(), g.mem(g.screen_addr, 1024)[:960].hex()]
print(json.dumps(out))
"""

    @classmethod
    def setUpClass(cls) -> None:
        tiles = ba.parse_tiles(ROOT / "assets" / "tiles.txt")
        cls.levels = ba.load_levels(ROOT / "assets", tiles)
        cls.size = (max(ba.level_size(lv) for lv in cls.levels) + 255) // 256 * 256  # the monitor dumps whole pages
        script = cls.SCRIPT % {"root": str(ROOT), "count": len(cls.levels), "buf": LEVEL_BUF, "size": cls.size}
        env = {**os.environ, "ATARI_IMAGE": str(TEST_CAR), "ATARI_LABELS": str(TEST_LABELS)}
        r = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, timeout=600)
        if r.returncode:
            raise RuntimeError(r.stderr[-2000:])
        cls.out = json.loads(r.stdout.strip().splitlines()[-1])

    def test_it_boots_to_the_title(self) -> None:
        self.assertEqual(self.out["boot_mode"], 0)

    def test_every_level_is_copied_into_the_buffer_as_the_compiler_wrote_it(self) -> None:
        for index, lv in enumerate(self.levels):
            idx, _, _, _, buf, _ = self.out[str(index)]
            self.assertEqual(idx, index)
            packed = bytes(ba.rle_zeros(lv["data"][:960]))
            self.assertEqual(bytes.fromhex(buf)[:len(packed)], packed, f"level {index + 1}: the map in the buffer")
            self.assertEqual(bytes.fromhex(buf)[len(packed):len(packed) + 2], bytes(lv["spawn"]), f"level {index + 1}: spawn")

    def test_every_level_starts_with_its_dots_and_its_spawn_point(self) -> None:
        for index, lv in enumerate(self.levels):
            _, px, _, left, _, _ = self.out[str(index)]
            self.assertEqual(left, lv["items"], f"level {index + 1}: dots")
            self.assertEqual(px, lv["spawn"][0] * 4, f"level {index + 1}: spawn x")

    def test_the_screen_is_drawn_from_the_level(self) -> None:
        for index, lv in enumerate(self.levels):
            screen = bytes.fromhex(self.out[str(index)][5])
            expected = bytes(lv["data"][:960])
            rows = {r for _, r, _ in lv["blades"]}  # blades redraw their rows every frame
            same = sum(1 for i in range(40, 960) if i // 40 not in rows and screen[i] == expected[i])
            total = sum(1 for i in range(40, 960) if i // 40 not in rows)
            self.assertGreater(same, total * 0.97, f"level {index + 1}: only {same} of {total} tiles match")


if __name__ == "__main__":
    unittest.main()
