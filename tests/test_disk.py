"""Tests for the disk build (tools/mkatr.py, tools/diskboot.s, ``ca65 -D DISK``).

The first groups need nothing built: they write made-up files to made-up disks and read them back with a second, independent
reader. The next checks the disk ``task build-disk`` made (build/atarigame.atr) and is skipped if there is none. The last boots
``task build-disk-test``'s disk in atari800, which runs the real boot loader, and checks that the game came up with every
level intact.
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_assets as ba  # noqa: E402
import lvpack  # noqa: E402
import mkatr  # noqa: E402
import mkxex  # noqa: E402
from mkatr import DATA, DiskError, SECTOR  # noqa: E402

ATR = ROOT / "build" / "atarigame.atr"
XEX = ROOT / "build" / "disk" / "atarigame.xex"
TEST_ATR = ROOT / "build" / "atarigame-disk-test.atr"
TEST_XEX = ROOT / "build" / "disk-test" / "atarigame.xex"
TEST_LABELS = ROOT / "build" / "disk-test" / "atarigame.lbl"


def program(*segments: tuple[int, int]) -> bytes:
    """A binary load file with one segment of made-up bytes for each (address, length), run at the first."""
    return mkxex.pack([(a, bytes((a + i * 7) & 0xFF for i in range(n))) for a, n in segments], segments[0][0])


def read_chain(raw: bytes, first: int) -> bytes:
    """What DOS does, written again from scratch: follow the sector links of a file in an .atr image and join its bytes."""
    out, n, seen = b"", first, set()
    while n:
        assert n not in seen, "the chain loops"
        seen.add(n)
        sec = raw[16 + (n - 1) * 128:16 + n * 128]
        out += sec[:sec[127]]
        n = (sec[125] & 3) << 8 | sec[126]
    return out


def directory(raw: bytes) -> dict[str, tuple[int, int]]:
    """{name: (first sector, sector count)} read from sectors 361-368."""
    out = {}
    for s in range(361, 369):
        sec = raw[16 + (s - 1) * 128:16 + s * 128]
        for i in range(8):
            e = sec[i * 16:(i + 1) * 16]
            if e[0] & 0x40 and not e[0] & 0x80:
                out[(e[5:13].decode().rstrip() + "." + e[13:16].decode().rstrip()).rstrip(".")] = (e[3] | e[4] << 8, e[1] | e[2] << 8)
    return out


def free_bits(raw: bytes) -> set[int]:
    vtoc = raw[16 + 359 * 128:16 + 360 * 128]
    return {n for n in range(720) if vtoc[10 + n // 8] & (0x80 >> (n % 8))}


class FileSystem(unittest.TestCase):
    def test_a_blank_disk_has_a_vtoc_that_leaves_out_the_boot_sectors_the_vtoc_and_the_directory(self) -> None:
        raw = mkatr.Disk.blank().to_atr()
        free = free_bits(raw)
        for n in [0, 1, 2, 3, 360, *range(361, 369)]:
            self.assertNotIn(n, free, f"sector {n}")
        vtoc = raw[16 + 359 * 128:16 + 360 * 128]
        self.assertEqual(vtoc[0], 2)
        self.assertEqual(len(free), 707)
        self.assertEqual(vtoc[1] | vtoc[2] << 8, 707)
        self.assertEqual(vtoc[3] | vtoc[4] << 8, 707)

    def test_the_header_is_a_90k_atr(self) -> None:
        raw = mkatr.Disk.blank().to_atr()
        self.assertEqual(raw[:2], b"\x96\x02")
        self.assertEqual(struct.unpack("<H", raw[2:4])[0] * 16, 720 * 128)
        self.assertEqual(struct.unpack("<H", raw[4:6])[0], 128)
        self.assertEqual(len(raw), 16 + 720 * 128)

    def test_a_file_reads_back_through_its_sector_links(self) -> None:
        data = bytes(range(256)) * 9 + b"end"
        disk = mkatr.Disk.blank()
        first, count = disk.add_file("AUTORUN.SYS", data)
        raw = disk.to_atr()
        self.assertEqual(read_chain(raw, first), data)
        self.assertEqual(count, -(-len(data) // DATA))
        self.assertEqual(directory(raw), {"AUTORUN.SYS": (first, count)})
        self.assertEqual(disk.read_file("autorun.sys"), data)

    def test_the_last_sector_says_how_many_bytes_it_holds_and_links_to_none(self) -> None:
        disk = mkatr.Disk.blank()
        first, count = disk.add_file("A.BIN", bytes(DATA * 2 + 5))
        last = disk.chain(first, count)[-1]
        sec = bytes(disk.sector(last))
        self.assertEqual(sec[127], 5)
        self.assertEqual(sec[125] & 3, 0)
        self.assertEqual(sec[126], 0)

    def test_every_sector_of_a_file_carries_its_directory_number_and_is_taken_in_the_bitmap(self) -> None:
        disk = mkatr.Disk.blank()
        disk.add_file("ONE.BIN", bytes(300))
        first, count = disk.add_file("TWO.BIN", bytes(300))
        slot = [e for e in disk.entries() if e[4] == "TWO.BIN"][0][0]
        for n in disk.chain(first, count):
            self.assertEqual(bytes(disk.sector(n))[125] >> 2, slot)
            self.assertFalse(disk.is_free(n))

    def test_the_free_count_matches_the_bitmap_after_adding_and_deleting(self) -> None:
        disk = mkatr.Disk.blank()
        disk.add_file("ONE.BIN", bytes(1000))
        disk.add_file("TWO.BIN", bytes(5000))
        self.assertEqual(disk.free_count(), len(disk.free_sectors()))
        self.assertTrue(disk.delete("ONE.BIN"))
        self.assertEqual(disk.free_count(), len(disk.free_sectors()))
        self.assertEqual(disk.free_count(), 707 - 40)
        self.assertFalse(disk.delete("ONE.BIN"))

    def test_writing_a_file_again_replaces_it_and_frees_the_old_sectors(self) -> None:
        disk = mkatr.Disk.blank()
        disk.add_file("AUTORUN.SYS", bytes(5000))
        before = disk.free_count()
        disk.add_file("AUTORUN.SYS", bytes(2000))
        self.assertGreater(disk.free_count(), before)
        self.assertEqual(len(disk.entries()), 1)
        self.assertEqual(disk.read_file("AUTORUN.SYS"), bytes(2000))

    def test_a_disk_too_full_or_a_directory_too_full_is_an_error(self) -> None:
        disk = mkatr.Disk.blank()
        with self.assertRaisesRegex(DiskError, "free"):
            disk.add_file("BIG.BIN", bytes(DATA * 708))
        disk = mkatr.Disk.blank()
        for i in range(64):
            disk.add_file(f"F{i}.BIN", b"x")
        with self.assertRaisesRegex(DiskError, "directory is full"):
            disk.add_file("ONE.TOO", b"x")

    def test_names_are_checked(self) -> None:
        for bad in ("toolongname.bin", "A.LONG", "1ST.BIN", "A B.BIN", ""):
            with self.assertRaises(DiskError, msg=bad):
                mkatr.split_name(bad)
        self.assertEqual(mkatr.split_name("autorun.sys"), b"AUTORUN SYS")

    def test_a_disk_that_is_not_single_or_enhanced_density_is_refused(self) -> None:
        with self.assertRaisesRegex(DiskError, "not an .atr"):
            mkatr.Disk.from_atr(b"\0" * 100)
        double = b"\x96\x02" + struct.pack("<HHB", 0, 256, 0) + bytes(9) + bytes(720 * 256)
        with self.assertRaisesRegex(DiskError, "128 byte"):
            mkatr.Disk.from_atr(double)


class Base(unittest.TestCase):
    """--base: the game is added to a copy of a DOS disk and the rest of it is left alone."""

    def dos_disk(self) -> bytes:
        disk = mkatr.Disk.blank()
        disk.data[:3 * SECTOR] = bytes((i * 3) & 0xFF for i in range(3 * SECTOR))   # stands in for DOS's boot sectors
        disk.add_file("DOS.SYS", bytes(range(256)) * 20)
        disk.add_file("DUP.SYS", bytes(range(255, -1, -1)) * 30)
        return disk.to_atr()

    def test_the_dos_files_and_its_boot_sectors_survive_and_the_game_is_added(self) -> None:
        base = self.dos_disk()
        xex = program((0x2000, 3000), (0x6000, 1024))
        with tempfile.TemporaryDirectory() as tmp:
            disk, first, count = mkatr.build(xex, base, Path(tmp))
        raw = disk.to_atr()
        self.assertEqual(raw[16:16 + 3 * SECTOR], base[16:16 + 3 * SECTOR])
        names = directory(raw)
        self.assertEqual(set(names), {"DOS.SYS", "DUP.SYS", "AUTORUN.SYS"})
        self.assertEqual(read_chain(raw, names["DOS.SYS"][0]), bytes(range(256)) * 20)
        self.assertEqual(read_chain(raw, names["DUP.SYS"][0]), bytes(range(255, -1, -1)) * 30)
        self.assertEqual(read_chain(raw, first), xex)

    def test_an_autorun_that_is_already_there_is_replaced(self) -> None:
        disk = mkatr.Disk.from_atr(self.dos_disk())
        disk.add_file("AUTORUN.SYS", b"old")
        xex = program((0x2000, 500))
        with tempfile.TemporaryDirectory() as tmp:
            out, first, _ = mkatr.build(xex, disk.to_atr(), Path(tmp))
        self.assertEqual(sum(1 for e in out.entries() if e[4] == "AUTORUN.SYS"), 1)
        self.assertEqual(out.read_file("AUTORUN.SYS"), xex)

    def test_a_130k_dos_25_disk_is_accepted_and_only_the_first_720_sectors_are_used(self) -> None:
        base = mkatr.Disk.blank()
        ed = mkatr.Disk(bytes(base.data) + bytes(320 * SECTOR), 1040)
        with tempfile.TemporaryDirectory() as tmp:
            out, first, count = mkatr.build(program((0x2000, 4000)), ed.to_atr(), Path(tmp))
        self.assertEqual(out.sectors, 1040)
        self.assertTrue(all(n < 720 for n in out.chain(first, count)))

    def test_a_program_that_loads_into_the_area_dos_uses_is_refused(self) -> None:
        old = program((0x0700, 100), (0x2000, 100))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(DiskError, "area DOS uses"):
                mkatr.build(old, self.dos_disk(), Path(tmp))


@unittest.skipUnless(shutil.which("ca65"), "needs cc65")
class BootDisk(unittest.TestCase):
    """The disk with its own boot loader (no --base)."""

    def build(self, xex: bytes) -> tuple[bytes, int]:
        with tempfile.TemporaryDirectory() as tmp:
            disk, first, _ = mkatr.build(xex, None, Path(tmp))
        return disk.to_atr(), first

    def test_the_boot_header_names_the_sectors_the_address_and_where_the_file_starts(self) -> None:
        raw, first = self.build(program((0x2000, 2000)))
        boot = raw[16:16 + 3 * SECTOR]
        self.assertEqual(boot[0], 0)
        self.assertIn(boot[1], (1, 2, 3))
        self.assertEqual(struct.unpack("<H", boot[2:4])[0], 0x0700)
        self.assertEqual(struct.unpack("<H", boot[mkatr.FIRST_OFFSET:mkatr.FIRST_OFFSET + 2])[0], first)
        self.assertEqual(boot[6], 0x4C)                    # jmp loader, the first thing the OS runs
        self.assertEqual(directory(raw)["AUTORUN.SYS"][0], first)

    def test_the_loader_fits_the_boot_sectors_and_leaves_the_buffer_alone(self) -> None:
        raw, _ = self.build(program((0x2000, 100)))
        used = raw[16 + 1:16 + 2][0] * SECTOR
        self.assertLessEqual(used, 3 * SECTOR)
        self.assertLessEqual(0x0700 + used, 0x0900, "the loader runs into its sector buffer at $0900")

    def test_a_program_over_the_loader_is_refused(self) -> None:
        for start in (0x0700, 0x0800, 0x0900, 0x097F):
            with self.assertRaisesRegex(DiskError, "boot loader", msg=hex(start)):
                self.build(program((start, 16), (0x2000, 16)))
        self.build(program((0x0980, 16), (0x2000, 16)))     # just past it is fine

    def test_the_file_is_the_program_byte_for_byte(self) -> None:
        xex = program((0x2000, 5000), (0x6000, 1024), (0xB600, 3000))
        raw, first = self.build(xex)
        self.assertEqual(read_chain(raw, first), xex)


@unittest.skipUnless(ATR.exists() and XEX.exists(), "run `task build-disk` first")
class Disk(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raw = ATR.read_bytes()
        cls.xex = XEX.read_bytes()

    def test_it_is_a_90k_disk_holding_the_game_as_autorun_sys(self) -> None:
        self.assertEqual(len(self.raw), 16 + 720 * 128)
        names = directory(self.raw)
        self.assertEqual(list(names), ["AUTORUN.SYS"])
        self.assertEqual(read_chain(self.raw, names["AUTORUN.SYS"][0]), self.xex)

    def test_nothing_loads_into_the_area_dos_uses(self) -> None:
        for start, end in mkatr.xex_segments(self.xex):
            if (start, end) != (0x02E0, 0x02E1):
                self.assertGreaterEqual(start, 0x2000, f"segment ${start:04X}-${end:04X}")

    def test_it_runs_from_the_games_start_label(self) -> None:
        labels = {}
        for line in (ROOT / "build" / "disk" / "atarigame.lbl").read_text().splitlines():
            parts = line.split()
            labels[parts[2].lstrip(".")] = int(parts[1], 16)
        segs = {}
        i = 2
        while i < len(self.xex):
            a, b = struct.unpack("<HH", self.xex[i:i + 4])
            segs[a] = self.xex[i + 4:i + 5 + b - a]
            i += 5 + b - a
        self.assertEqual(struct.unpack("<H", segs[0x02E0])[0], labels["start"])

    def test_the_disk_carries_every_level(self) -> None:
        template = json.loads((ROOT / "build" / "disk" / "template.json").read_text())
        tiles = ba.parse_tiles(ROOT / "assets" / "tiles.txt")
        levels = ba.load_levels(ROOT / "assets", tiles)
        memory = bytearray(0x10000)
        i = 2
        while i < len(self.xex):
            a, b = struct.unpack("<HH", self.xex[i:i + 4])
            memory[a:b + 1] = self.xex[i + 4:i + 5 + b - a]
            i += 5 + b - a
        base, maxn = template["tables"], template["max"]
        self.assertEqual(memory[base + 13 * maxn], len(levels), "the count in wrap_tab")
        for n, lv in enumerate(levels):
            addr = memory[base + n] | memory[base + maxn + n] << 8
            body, _ = lvpack.level_body(lv)
            self.assertEqual(bytes(memory[addr:addr + len(body)]), body, lv["name"])
            self.assertEqual(memory[base + 2 * maxn + n], lv["items"], lv["name"])


@unittest.skipUnless(TEST_ATR.exists() and TEST_LABELS.exists() and shutil.which("atari800"), "run `task build-disk-test` first")
class EmulatorTests:
    """Boots a disk in atari800 (the OS runs tools/diskboot.s) and plays every level on it. ``names``: the levels the disk is made
    with (lvpack.py's choice, in the temporary disk these tests make from build/disk-test's program), or None for ``task build-disk-test``'s own."""

    names: list[str] | None = None

    SCRIPT = r"""
import json, sys
sys.path.insert(0, %(root)r)
from tools.headless import Game, CLEAR, PLAY, CLEAR_FRAMES
out = {"levels": {}, "mem": {}}
with Game() as g:
    out["boot_mode"] = g.mode
    out["basicf"] = g.mem(0x300, 256)[0xF8]
    out["wrap"] = list(g.mem(g.labels["wrap_tab"], 256)[:2])
    for start, size in %(segments)r:
        out["mem"][str(start)] = g.mem(start, size).hex()
    g.start_game()
    for index in range(%(count)d):
        g.poke("level", index)
        g.poke("lvlidx", (index - 1) & 255)
        g.poke("mode", CLEAR)
        g.poke("mtimer", CLEAR_FRAMES - 1)
        g.step()
        g.run_until(lambda g: g.mode == PLAY, limit=100, every=1)
        out["levels"][str(index)] = [g.lvlidx, g.px, g.left, g.mem(g.screen_addr, 1024)[:960].hex()]
print(json.dumps(out))
"""

    @classmethod
    def setUpClass(cls) -> None:
        tiles = ba.parse_tiles(ROOT / "assets" / "tiles.txt")
        cls.levels = ba.load_levels(ROOT / "assets", tiles)
        image = TEST_ATR
        tmp = None
        if cls.names:
            cls.levels = ba.select_levels(cls.levels, cls.names)
            template = json.loads((ROOT / "build" / "disk-test" / "template.json").read_text())
            cls.xex = lvpack.make_xex(template, cls.levels)
            tmp = tempfile.TemporaryDirectory()
            disk, _, _ = mkatr.build(cls.xex, None, Path(tmp.name))
            image = Path(tmp.name) / "game.atr"
            image.write_bytes(disk.to_atr())
        else:
            cls.xex = TEST_XEX.read_bytes()
        # every segment but the character set, which the game edits as soon as it runs (the door's glyphs), and the run address
        cls.segs = [(a, b) for a, b in mkatr.xex_segments(cls.xex) if a not in (0x6000, 0x02E0)]
        segments = [(a, (b - a + 256) // 256 * 256) for a, b in cls.segs]   # the monitor dumps whole pages
        script = cls.SCRIPT % {"root": str(ROOT), "count": len(cls.levels), "segments": segments}
        env = {**os.environ, "ATARI_IMAGE": str(image), "ATARI_LABELS": str(TEST_LABELS)}
        r = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, timeout=600)
        if tmp:
            tmp.cleanup()
        if r.returncode:
            raise RuntimeError(r.stderr[-2000:])
        cls.out = json.loads(r.stdout.strip().splitlines()[-1])

    def test_the_game_knows_how_many_levels_it_has_and_how_many_the_demo_plays(self) -> None:
        self.assertEqual(self.out["wrap"], [len(self.levels), min(3, len(self.levels))])

    def test_it_boots_to_the_title(self) -> None:
        self.assertEqual(self.out["boot_mode"], 0)

    def test_basic_is_off_and_stays_off(self) -> None:
        self.assertEqual(self.out["basicf"], 1)

    def test_the_loader_put_every_segment_of_the_file_where_it_belongs(self) -> None:
        i = 2
        data = {}
        while i < len(self.xex):
            a, b = struct.unpack("<HH", self.xex[i:i + 4])
            data[a] = self.xex[i + 4:i + 5 + b - a]
            i += 5 + b - a
        for start, _ in self.segs:
            want = data[start]
            got = bytes.fromhex(self.out["mem"][str(start)])[:len(want)]
            skip = 0x0800 if start == 0x9C00 else 0     # the song's player rewrites itself while it runs: compare the module after it
            self.assertEqual(got[skip:], want[skip:], f"the segment at ${start:04X}")

    def test_every_level_starts_with_its_dots_and_its_spawn_point(self) -> None:
        for index, lv in enumerate(self.levels):
            idx, px, left, _ = self.out["levels"][str(index)]
            self.assertEqual(idx, index)
            self.assertEqual(left, lv["items"], f"level {index + 1}: dots")
            self.assertEqual(px, lv["spawn"][0] * 4, f"level {index + 1}: spawn x")

    def test_the_screen_is_drawn_from_the_level(self) -> None:
        for index, lv in enumerate(self.levels):
            screen = bytes.fromhex(self.out["levels"][str(index)][3])
            expected = bytes(lv["data"][:960])
            rows = {r for _, r, _ in lv["blades"]}  # blades redraw their rows every frame
            same = sum(1 for i in range(40, 960) if i // 40 not in rows and screen[i] == expected[i])
            total = sum(1 for i in range(40, 960) if i // 40 not in rows)
            self.assertGreater(same, total * 0.97, f"level {index + 1}: only {same} of {total} tiles match")


class Emulator(EmulatorTests, unittest.TestCase):
    """The disk ``task build-disk-test`` made: every level."""


class EmulatorChosen(EmulatorTests, unittest.TestCase):
    """Two levels, named in the wrong order: the disk has them in level number order, and nothing else."""

    names = ["level5", "level2"]


class EmulatorOne(EmulatorTests, unittest.TestCase):
    """A single level: the demo has only that one to play."""

    names = ["level4"]


if __name__ == "__main__":
    unittest.main()
