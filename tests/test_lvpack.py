"""Tests for tools/lvpack.py: putting levels into the disk build's free memory and level tables.

Most need nothing built: they use a made-up template and read the result back with a second reader (the game's own: expand the
zero-run map, follow the tables). The last group checks the template ``task build-disk`` wrote, and is skipped if there is none.
"""

from __future__ import annotations

import base64
import json
import re
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_assets as ba  # noqa: E402
import lvpack  # noqa: E402
import mkatr  # noqa: E402

TEMPLATE_FILE = ROOT / "build" / "disk" / "template.json"
SRC = ROOT / "src" / "main.s"


def level(name: str, number: float = 1, filler: int = 3, pegs: int = 0, items: int = 4) -> dict:
    data = [0] * 1024
    for i in range(40, 40 + filler):
        data[i] = 7
    return {"name": name, "number": number, "data": data, "spawn": (5, 20), "items": items,
            "pegs": [(8, 16, 4, 40, 1, 0)] * pegs, "blades": [(3, 4, None)], "slides": [(9, 10, 5, 1, 0), (20, 4, 6, 2, 1)],
            "buttons": [(1, 2, 3, 0)], "links": [(1, 0, 20, 4, 6)], "gravs": [(1, 1, 2, 2)], "linked": {1}}


def template(maxn: int = 8, areas: tuple = ((0x7A00, 600), (0xA800, 400), (0x5400, 300))) -> dict:
    return {"version": 1, "max": maxn, "demo": 3, "run": 0x2000, "tables": 0x7800, "names": lvpack.TABLES,
            "areas": [list(a) for a in areas], "segments": [[0x2000, base64.b64encode(b"code").decode()]],
            "boot": base64.b64encode(bytes(128)).decode()}


def memory(segments: list[tuple[int, bytes]]) -> bytearray:
    mem = bytearray(0x10000)
    for addr, data in segments:
        mem[addr:addr + len(data)] = data
    return mem


def unrle(mem: bytearray, addr: int) -> bytes:
    """The game's copy_map, again: a 0 is followed by the number of zeros; stops at 960 bytes."""
    out = bytearray()
    while len(out) < 960:
        b = mem[addr]
        addr += 1
        if b == 0:
            out += bytes(mem[addr])
            addr += 1
        else:
            out.append(b)
    return bytes(out)


class Body(unittest.TestCase):
    def test_a_body_is_as_long_as_the_asset_tool_says(self) -> None:
        for lv in (level("a"), level("b", pegs=5, filler=900)):
            body, at = lvpack.level_body(lv)
            self.assertEqual(len(body), ba.level_size(lv))
            self.assertLess(at["pegs"], at["blades"])
            self.assertLess(at["blades"], at["slides"])
            self.assertLess(at["slides"], at["links"])

    def test_the_parts_start_where_the_tables_will_point(self) -> None:
        lv = level("a", pegs=2)
        body, at = lvpack.level_body(lv)
        self.assertEqual(body[at["pegs"]], 2)
        self.assertEqual(body[at["blades"]], 1)
        self.assertEqual(list(body[at["blades"] + 1:at["blades"] + 4]), [3, 4, 255])        # no delay of its own: 255
        self.assertEqual(body[at["slides"]], 2)
        self.assertEqual(list(body[at["slides"] + 1:at["slides"] + 7]), [9, 10, 5 | 16, 20, 4, 6 | 32 | 64 | 128])
        self.assertEqual(body[at["links"]], 1)                                              # one button, then one link, then one falling part
        self.assertEqual(list(body[at["links"] + 1:at["links"] + 5]), [1, 2, 3, 0])
        self.assertEqual(list(body[at["links"] + 5:at["links"] + 10]), [1, (1 << 4) | 0, 20, 4, 6])
        self.assertEqual(list(body[-5:]), [1, 1, 1, 2, 2])

    def test_the_shipped_levels_are_what_the_asset_tools_assembler_output_has(self) -> None:
        levels = ba.load_levels(ROOT / "assets", ba.parse_tiles(ROOT / "assets" / "tiles.txt"))
        for lv in levels:
            body, at = lvpack.level_body(lv)
            self.assertEqual(len(body), ba.level_size(lv), lv["name"])
            self.assertEqual(list(body[at["pegs"]:at["pegs"] + 1]), [len(lv["pegs"])], lv["name"])


class Place(unittest.TestCase):
    def test_maps_fill_an_area_then_move_on_and_do_not_come_back(self) -> None:
        areas = [(0x1000, 100), (0x2000, 50), (0x3000, 1000)]
        self.assertEqual(lvpack.place([60, 30, 40, 5], areas), [0x1000, 0x1000 + 60, 0x2000, 0x2000 + 40])
        # the 5 would have fitted the first area, but the maps have moved on
        self.assertEqual(lvpack.place([60, 60, 5], areas), [0x1000, 0x3000, 0x3000 + 60])

    def test_a_map_is_never_split(self) -> None:
        addrs = lvpack.place([90, 90, 90], [(0x1000, 100), (0x2000, 100), (0x3000, 100)])
        self.assertEqual(addrs, [0x1000, 0x2000, 0x3000])

    def test_too_many_maps_is_an_error_that_says_so(self) -> None:
        with self.assertRaisesRegex(lvpack.PackError, "do not fit.*level 3 is the first"):
            lvpack.place([60, 60, 60], [(0x1000, 100), (0x2000, 70)])

    def test_nothing_fits_an_empty_list_of_areas(self) -> None:
        with self.assertRaises(lvpack.PackError):
            lvpack.place([1], [])


class Pack(unittest.TestCase):
    def pack(self, levels: list[dict], **kw) -> tuple[dict, bytearray]:
        t = template(**kw)
        return t, memory(lvpack.pack(t, levels))

    def test_the_tables_find_every_map_and_its_parts(self) -> None:
        levels = [level("a", 1, filler=3), level("b", 2, filler=80, pegs=3, items=9), level("c", 3, filler=500, items=1)]
        t, mem = self.pack(levels, areas=((0x7A00, 700), (0xA800, 700), (0x5400, 300)))
        maxn, base = t["max"], t["tables"]
        col = {name: base + i * maxn for i, name in enumerate(lvpack.TABLES)}
        for n, lv in enumerate(levels):
            addr = mem[col["level_lo"] + n] | mem[col["level_hi"] + n] << 8
            self.assertEqual(unrle(mem, addr), bytes(lv["data"][:960]), lv["name"])
            at = lvpack.level_body(lv)[1]
            for key, part in (("pg", "pegs"), ("bl", "blades"), ("sl", "slides"), ("lk", "links")):
                got = mem[col[f"level_{key}_lo"] + n] | mem[col[f"level_{key}_hi"] + n] << 8
                self.assertEqual(got, addr + at[part], f"{lv['name']} {part}")
            self.assertEqual(mem[col["level_items"] + n], lv["items"])
            self.assertEqual((mem[col["level_sx"] + n], mem[col["level_sy"] + n]), (20, 160))
        self.assertEqual(list(mem[base + 13 * maxn:base + 13 * maxn + 2]), [3, 3])

    def test_the_demo_plays_no_more_maps_than_there_are(self) -> None:
        for count, demo in ((1, 1), (2, 2), (3, 3), (5, 3)):
            t, mem = self.pack([level(f"l{i}", i) for i in range(count)], areas=((0x7A00, 5000),))
            self.assertEqual(list(mem[t["tables"] + 13 * t["max"]:][:2]), [count, demo])

    def test_the_maps_land_in_the_areas_in_order(self) -> None:
        levels = [level(f"l{i}", i, filler=200) for i in range(4)]
        size = ba.level_size(levels[0])
        t, mem = self.pack(levels, areas=((0x7A00, size * 2 + 10), (0xA800, size + 10), (0x5400, size * 3)))
        lo = lambda n: mem[t["tables"] + n] | mem[t["tables"] + t["max"] + n] << 8  # noqa: E731
        self.assertEqual([lo(n) for n in range(4)], [0x7A00, 0x7A00 + size, 0xA800, 0x5400])

    def test_only_the_areas_in_use_are_written(self) -> None:
        segs = lvpack.pack(template(), [level("a")])
        self.assertEqual([a for a, _ in segs], [0x7800, 0x7A00])

    def test_the_tables_have_room_for_the_template_s_count_and_no_more(self) -> None:
        levels = [level(f"l{i}", i, filler=1) for i in range(9)]
        with self.assertRaisesRegex(lvpack.PackError, "room for 8"):
            lvpack.pack(template(maxn=8, areas=((0x7A00, 9000),)), levels)
        with self.assertRaisesRegex(lvpack.PackError, "no levels"):
            lvpack.pack(template(), [])

    def test_a_pack_that_does_not_fit_says_so(self) -> None:
        with self.assertRaisesRegex(lvpack.PackError, "do not fit"):
            lvpack.pack(template(areas=((0x7A00, 10),)), [level("a")])

    def test_the_xex_is_in_address_order_and_runs_at_the_start(self) -> None:
        xex = lvpack.make_xex(template(), [level("a"), level("b", 2)])
        starts = [a for a, _ in mkatr.xex_segments(xex)]
        self.assertEqual(starts[:-1], sorted(starts[:-1]))
        self.assertEqual(starts[-1], 0x02E0)
        self.assertEqual(starts[:3], [0x2000, 0x7800, 0x7A00])


class Source(unittest.TestCase):
    def test_the_tool_and_the_game_agree_on_the_demo_levels(self) -> None:
        m = re.search(r"^DEMO_LEVELS\s*=\s*(\d+)", SRC.read_text(), re.M)
        self.assertEqual(int(m.group(1)), lvpack.DEMO_LEVELS)

    def test_the_tables_are_declared_in_the_order_the_tool_expects(self) -> None:
        text = SRC.read_text()
        at = text.index("LEVEL_MAX = ")
        names = re.findall(r"^(level_\w+|wrap_tab):\s+\.res", text[at:at + 3000], re.M)
        self.assertEqual(names, lvpack.TABLES + ["wrap_tab"])


@unittest.skipUnless(TEMPLATE_FILE.exists(), "run `task build-disk` first")
class RealTemplate(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.t = json.loads(TEMPLATE_FILE.read_text())
        cls.levels = ba.load_levels(ROOT / "assets", ba.parse_tiles(ROOT / "assets" / "tiles.txt"))

    def test_the_tables_are_in_the_area_the_config_gives_them(self) -> None:
        self.assertEqual(self.t["tables"], 0x7800)
        self.assertEqual(self.t["max"], 32)
        self.assertEqual(self.t["areas"][0][0], 0x7800 + 13 * 32 + 2)
        self.assertEqual(sum(self.t["areas"][0]), 0x8000)
        self.assertEqual(self.t["areas"][1], [0xA800, 0x0B50])
        self.assertEqual(sum(self.t["areas"][2]), 0x6000)

    def test_the_segments_are_the_program_without_any_maps(self) -> None:
        starts = [a for a, _ in self.t["segments"]]
        self.assertEqual(starts, [0x2000, 0x6000, 0x9C00, 0xB600])

    def test_every_level_there_is_fits_with_room_to_spare(self) -> None:
        segs = lvpack.pack(self.t, self.levels)
        used = sum(len(b) for a, b in segs if a != self.t["tables"])
        room = sum(s for _, s in self.t["areas"])
        self.assertLess(used, room * 0.5)

    def test_a_disk_of_the_most_levels_the_areas_hold_still_builds_and_one_more_is_refused(self) -> None:
        small = {**level("x", 1, filler=1)}
        size = ba.level_size(small)
        most = sum(s // size for _, s in self.t["areas"])
        many = [{**small, "name": f"l{i}"} for i in range(min(self.t["max"], most))]
        lvpack.pack(self.t, many)
        areas = [[a, size * 2] for a in (0x7A00, 0xA800)]
        with self.assertRaises(lvpack.PackError):
            lvpack.pack({**self.t, "areas": areas}, [{**small, "name": f"l{i}"} for i in range(5)])

    def test_the_boot_sectors_are_three_at_most_and_say_where_the_file_starts_once_it_is_known(self) -> None:
        boot = base64.b64decode(self.t["boot"])
        self.assertEqual(len(boot) % 128, 0)
        self.assertLessEqual(len(boot), 3 * 128)
        self.assertEqual(struct.unpack("<H", boot[mkatr.FIRST_OFFSET:mkatr.FIRST_OFFSET + 2])[0], 0)


if __name__ == "__main__":
    unittest.main()
