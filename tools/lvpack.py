#!/usr/bin/env python3
"""Put levels into the disk build: the program has room and tables for them, and this fills both in.

    lvpack.py build/disk -o build/disk/atarigame.xex                    # every level
    lvpack.py build/disk -o build/disk/atarigame.xex --levels level1,level4

``ca65 -D DISK`` and ``ld65 -C cfg/atari-disk.cfg`` leave the program in build/disk/ without any maps: only the tables that say
which maps there are and where (src/main.s, LVTAB at $7800), and areas of free memory. This tool

  * writes build/disk/template.json: the program's segments, the boot sectors, where the tables are, and the free areas. The
    editor's "Make a disk" reads it, and does what the rest of this file does, in the page (web/diskbuild.mjs);
  * packs the levels into the free areas in level number order (a level is never split, and once the maps have moved on to the
    next area they do not come back), fills in the tables, and writes the whole program as a binary load file (.xex), which
    tools/mkatr.py then puts on a disk.

Levels are in play order: the numbers the files give them (tools/build_assets.py ``load_levels``).
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_assets as ba  # noqa: E402
import mkatr  # noqa: E402
import mkxex  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

TABLES = ["level_lo", "level_hi", "level_items", "level_pg_lo", "level_pg_hi", "level_bl_lo", "level_bl_hi",
          "level_sl_lo", "level_sl_hi", "level_lk_lo", "level_lk_hi", "level_sx", "level_sy"]   # the order of _tables in build_assets.py
DEMO_LEVELS = 3                        # src/main.s: the attract mode plays the first this many maps
HI_AREA = (0xA800, 0x0B50)             # above the title song ($B350 and up is the song's variables)
MAPS_END_LOW = 0x8000                  # the free area that follows the level tables ends where the title picture begins
CODE_END_LIMIT = 0x6000                # the character set


class PackError(Exception):
    pass


def level_body(lv: dict) -> tuple[bytes, dict[str, int]]:
    """The bytes of a level as the cartridge's and the old disk's assembler output had them (build_assets.py ``_level_body``): its
    zero-run map, its spawn point, and the tables of pegs, blades, slides, buttons, links and falling parts. Also where in the
    body the pegs, blades, slides and links start."""
    out = bytearray(ba.rle_zeros(lv["data"][:960]))
    out += bytes(lv["spawn"])
    at = {}
    at["pegs"] = len(out)
    out += bytes([len(lv["pegs"])])
    for x, y, lo, hi, d, k in lv["pegs"]:
        out += bytes([x, y, lo, hi, d, k])
    at["blades"] = len(out)
    out += bytes([len(lv["blades"])])
    for c, r, off in lv["blades"]:
        out += bytes([c, r, 255 if off is None else off])
    at["slides"] = len(out)
    out += bytes([len(lv["slides"])])
    for i, (c, r, length, d, h) in enumerate(lv["slides"]):
        out += bytes([c, r, length | (d << 4) | (h << 6) | (128 if i in lv["linked"] else 0)])
    at["links"] = len(out)
    out += bytes([len(lv["buttons"])])
    for c, r, length, g in lv["buttons"]:
        out += bytes([c, r, length, g])
    out += bytes([len(lv["links"])])
    for t, g, x, y, z in lv["links"]:
        out += bytes([(t << 4) | g, x, y, z])
    out += bytes([len(lv["gravs"])])
    for c, r, w, h in lv["gravs"]:
        out += bytes([c, r, w, h])
    assert len(out) == ba.level_size(lv)
    return bytes(out), at


def place(sizes: list[int], areas: list[tuple[int, int]]) -> list[int]:
    """The address of each of maps of these ``sizes``, filling the ``areas`` (start, size) in order. Raises PackError when they do not fit."""
    addrs: list[int] = []
    area, used = 0, 0
    for i, size in enumerate(sizes):
        while area < len(areas) and used + size > areas[area][1]:
            area, used = area + 1, 0
        if area >= len(areas):
            total = sum(sizes)
            room = sum(a[1] for a in areas)
            raise PackError(f"the levels do not fit: {len(sizes)} levels need {total} bytes (none is split between two areas of free memory), "
                            f"the disk has room for {room}; level {i + 1} is the first with no room")
        addrs.append(areas[area][0] + used)
        used += size
    return addrs


def pack(template: dict, levels: list[dict]) -> list[tuple[int, bytes]]:
    """The segments that carry ``levels`` (in play order): the filled in tables, and the maps in the free areas."""
    maxn = template["max"]
    if not levels:
        raise PackError("no levels selected")
    if len(levels) > maxn:
        raise PackError(f"{len(levels)} levels: the game's tables have room for {maxn}")
    bodies = [level_body(lv) for lv in levels]
    areas = [tuple(a) for a in template["areas"]]
    addrs = place([len(b) for b, _ in bodies], areas)
    cols: dict[str, list[int]] = {name: [0] * maxn for name in TABLES}
    for i, (lv, (body, at), base) in enumerate(zip(levels, bodies, addrs)):
        cols["level_lo"][i], cols["level_hi"][i] = base & 255, base >> 8
        cols["level_items"][i] = lv["items"]
        for key, part in zip(("pg", "bl", "sl", "lk"), ("pegs", "blades", "slides", "links")):
            where = base + at[part]
            cols[f"level_{key}_lo"][i], cols[f"level_{key}_hi"][i] = where & 255, where >> 8
        cols["level_sx"][i] = lv["spawn"][0] * 4
        cols["level_sy"][i] = lv["spawn"][1] * 8
    table = bytearray()
    for name in TABLES:
        table += bytes(cols[name])
    table += bytes([len(levels), min(DEMO_LEVELS, len(levels))])
    segs = [(template["tables"], bytes(table))]
    for start, _ in areas:
        mine = [(a, b) for a, (b, _) in zip(addrs, bodies) if start <= a < start + dict(areas)[start]]
        if mine:
            end = max(a + len(b) for a, b in mine)
            blob = bytearray(end - start)
            for a, b in mine:
                blob[a - start:a - start + len(b)] = b
            segs.append((start, bytes(blob)))
    return segs


def make_xex(template: dict, levels: list[dict]) -> bytes:
    """The program with these levels in it, as a binary load file."""
    segs = [(a, base64.b64decode(b)) for a, b in template["segments"]] + pack(template, levels)
    return mkxex.pack(sorted(segs), template["run"])


def labels(path: Path) -> dict[str, int]:
    out = {}
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == "al":
            out[parts[2].lstrip(".")] = int(parts[1], 16)
    return out


def make_template(build_dir: Path, name: str = "atarigame") -> dict:
    """What is in build/disk/ after ``ld65 -C cfg/atari-disk.cfg``, as a dict that goes in template.json."""
    lbl = labels(build_dir / f"{name}.lbl")
    try:
        base, hi = lbl["level_lo"], lbl["level_hi"]
        wrap = lbl["wrap_tab"]
    except KeyError as exc:
        raise PackError(f"{build_dir / (name + '.lbl')} has no label {exc}: was it built with -D DISK?") from None
    maxn = hi - base
    for i, t in enumerate(TABLES):
        if lbl.get(t) != base + i * maxn:
            raise PackError(f"the table {t} is not where the packer expects it ({lbl.get(t)} instead of {base + i * maxn}): see LVTAB in src/main.s")
    if wrap != base + len(TABLES) * maxn:
        raise PackError("wrap_tab does not follow the level tables")
    code = (build_dir / "code.bin").read_bytes()
    segments = [(0x2000, code), (0x6000, (build_dir / "charset.bin").read_bytes()), (0x9C00, (build_dir / "song.bin").read_bytes()),
                (0xB600, (build_dir / "splash.bin").read_bytes())]
    code_end = 0x2000 + len(code)
    if code_end > CODE_END_LIMIT:
        raise PackError(f"the program is ${code_end - 0x2000:04X} bytes: it runs into the character set at $6000")
    tables_end = wrap + 2
    areas = [(tables_end, MAPS_END_LOW - tables_end), HI_AREA, (code_end, CODE_END_LIMIT - code_end)]
    boot = mkatr.boot_sectors(build_dir, 0)
    return {
        "version": 1, "max": maxn, "demo": DEMO_LEVELS, "run": lbl["start"], "tables": base, "names": TABLES,
        "areas": [list(a) for a in areas],
        "segments": [[a, base64.b64encode(d).decode()] for a, d in segments],
        "boot": base64.b64encode(boot).decode(),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("build_dir", help="where ld65 put the program (build/disk)")
    ap.add_argument("-o", "--output", required=True, help="the .xex to write")
    ap.add_argument("--name", default="atarigame", help="the program's name: build_dir/NAME.lbl (default: atarigame)")
    ap.add_argument("--levels", default="", metavar="NAMES", help="comma separated level file names (default: every level)")
    ap.add_argument("--root", default=str(ROOT), help="the project, for assets/ (default: this one)")
    args = ap.parse_args(argv)
    try:
        build_dir = Path(args.build_dir)
        template = make_template(build_dir, args.name)
        (build_dir / "template.json").write_text(json.dumps(template))
        root = Path(args.root)
        levels = ba.load_levels(root / "assets", ba.parse_tiles(root / "assets" / "tiles.txt"))
        names = [n for n in args.levels.split(",") if n.strip()]
        if names:
            levels = ba.select_levels(levels, names)
        xex = make_xex(template, levels)
    except (PackError, ba.AssetError, OSError, mkatr.DiskError) as exc:
        print(f"lvpack: {exc}", file=sys.stderr)
        return 1
    Path(args.output).write_bytes(xex)
    print(f"{args.output}: {len(xex)} bytes with {len(levels)} levels ({', '.join(lv['name'] for lv in levels)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
