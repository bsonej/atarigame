#!/usr/bin/env python3
"""Turn the plain-text assets into ca65 include files in src/gen/.

    assets/tiles.txt         -> gen/tiles.inc    (T_<NAME> constants)  gen/charset.inc (1 KB character set)
                                gen/tileflags.inc (256-byte tables indexed by map byte: tile_flags = solid / one-way,
                                tile_canon = the plain tile a platform end cap, dotted tile or twin stands for)
                                gen/helix.inc (the chutes' thread, which the game scrolls)
    assets/font.txt          -> merged into the character set; gen/font.inc (.charmap lines so that
                                .byte "TEXT" in the source produces glyph ids)
    assets/sprites.txt       -> gen/sprites.inc  (player frames)
    assets/levels/*.txt      -> gen/levels.inc   (tile maps, start positions, item counts, pegs, level tables)
    assets/screens/*.txt     -> gen/screens.inc  (full-screen maps such as the title: screen_<name>)
    assets/splash.txt        -> gen/splash.inc   (the title picture, 160x176 pixels of ANTIC mode E, packed 4 pixels
                                to a byte, laid out so that no scan line crosses a 4 KB boundary; made from a picture
                                by tools/make_splash.py, which is not part of the build)

Usage: build_assets.py [--out src/gen]   (run from the project root)
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

COLS, ROWS = 40, 24
LEVEL_BYTES = 1024  # 960 tiles padded so the loader can copy whole pages
TILE_W, TILE_H = 4, 8
SPRITE_W, SPRITE_H = 8, 16
FONT_W, FONT_H = 3, 5
# Which of the 8 lines of a tile each font row is drawn on (None = blank): one blank line on top, then
# rows 0, 2 and 4 repeated so the 3x5 glyph fills an 8-line cell with roughly square-looking pixels.
FONT_LINES = [None, 0, 0, 1, 2, 2, 3, 4]
GLYPHS = 128  # ANTIC mode 4 uses a 128-glyph, 1 KB character set
F_SOLID, F_ONEWAY, F_DOT = 1, 2, 4
MAX_PEGS = 2
MAX_BLADES = 8
BLADE_W = 7  # tiles in a blade hazard (BLADE_W in web/engine.js and src/main.s)
MAX_SLIDES = 8
MAX_SLIDE_LEN = 15
SLIDE_DIR = {"r": 0, "l": 1, "d": 2, "u": 3}  # right, left, down, up
BLADE_CH = "B"
BLADE_DIGIT = set("01234567")
MAX_COLLECT = 250  # items + dots: the game counts them in one byte
SPLASH_W, SPLASH_H = 160, 176  # the title picture: ANTIC mode E, 2 bits a pixel, 40 bytes a line, 22 text rows tall
SPLASH_LINE = SPLASH_W // 4
SPLASH_SPLIT = 4096 // SPLASH_LINE  # lines that fit before the 4 KB boundary (ANTIC's address counter cannot cross it)


class AssetError(Exception):
    pass


def _bytes_block(values: list[int], per_line: int = 16) -> str:
    rows = []
    for i in range(0, len(values), per_line):
        rows.append("        .byte " + ",".join(f"${v:02X}" for v in values[i : i + per_line]))
    return "\n".join(rows)


def _is_comment(line: str) -> bool:
    """Comments are '# ' (hash and a space) or a lone '#': map and pixel rows never contain a space."""
    text = line.strip()
    return text == "#" or text.startswith("# ") or text.startswith("#!")


# ---------------------------------------------------------------- tiles


def _tile_id(path: Path, n: int, text: str) -> int:
    """The glyph id in a tile, cap, dot, twin or frame line."""
    try:
        tid = int(text)
    except ValueError:
        raise AssetError(f"{path}:{n}: tile id must be a number") from None
    if not 0 <= tid < GLYPHS:
        raise AssetError(f"{path}:{n}: tile id {tid} must be 0-{GLYPHS - 1}")
    return tid


def parse_tiles(path: Path) -> list[dict]:
    tiles: list[dict] = []
    cur: dict | None = None
    for n, text in (
        (n, t) for n, t in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if t.strip() and not t.strip().startswith("#")
    ):
        text = text.strip()
        if text.startswith("tile "):
            parts = text.split()
            if len(parts) < 4:
                raise AssetError(f"{path}:{n}: expected 'tile <id> <NAME> <char> [solid] [oneway] [alt] [glow]'")
            flags = parts[4:]
            for f in flags:
                if f not in ("solid", "oneway", "alt", "glow"):
                    raise AssetError(f"{path}:{n}: unknown tile flag {f!r} (use solid, oneway, alt, glow)")
            if "glow" in flags and "alt" in flags:
                raise AssetError(f"{path}:{n}: a tile cannot be both alt and glow (glow is the same tile in the other colour)")
            if "solid" in flags and "oneway" in flags:
                raise AssetError(f"{path}:{n}: a tile cannot be both solid and oneway")
            tid = _tile_id(path, n, parts[1])
            if not re.fullmatch(r"[A-Z][A-Z0-9_]*", parts[2]):
                raise AssetError(f"{path}:{n}: name {parts[2]!r} must be UPPER_CASE")
            char = None if parts[3] == "none" else parts[3]
            if char is not None and (len(char) != 1 or char in "@pq "):
                raise AssetError(f"{path}:{n}: map character must be one visible character other than '@', 'p' and 'q' (or 'none')")
            if any(t["id"] == tid for t in tiles):
                raise AssetError(f"{path}:{n}: duplicate tile id {tid}")
            if char is not None and any(t["char"] == char for t in tiles):
                raise AssetError(f"{path}:{n}: duplicate map character {char!r}")
            cur = {
                "id": tid,
                "byte": tid | 0x80 if "alt" in flags else tid,  # what the map holds
                "name": parts[2],
                "char": char,
                "solid": "solid" in flags,
                "oneway": "oneway" in flags,
                "glow": "glow" in flags,
                "rows": [],
            }
            tiles.append(cur)
        elif text.startswith("cap "):
            cur = parse_cap(path, n, text, tiles)
            tiles.append(cur)
        elif text.startswith("dot "):
            cur = parse_dot(path, n, text, tiles)
            tiles.append(cur)
        elif text.startswith("twin "):
            cur = parse_twin(path, n, text, tiles)
            tiles.append(cur)
        elif text.startswith("frame "):
            cur = parse_frame(path, n, text, tiles)
            tiles.append(cur)
        else:
            if cur is None:
                raise AssetError(f"{path}:{n}: pixel row before any 'tile' line")
            if not re.fullmatch(rf"[0-3]{{{TILE_W}}}", text):
                raise AssetError(f"{path}:{n}: tile rows are {TILE_W} digits 0-3, got {text!r}")
            cur["rows"].append(text)
            cur["auto"] = None  # (only caps have this; art that is typed in is used as written)
            if len(cur["rows"]) > TILE_H:
                raise AssetError(f"{path}:{n}: tile {cur['name']} has more than {TILE_H} rows")
    by_name = {t["name"]: t for t in tiles}
    for t in tiles:
        if t.get("auto") is not None:  # a cap with no art of its own: derive it from its family
            fam = by_name[t["family"]]
            if len(fam["rows"]) != TILE_H:
                raise AssetError(f"{path}: tile {fam['name']} has {len(fam['rows'])} rows, needs {TILE_H}")
            t["rows"] = auto_cap(fam["rows"], t["cap"], *t["auto"])
        if len(t["rows"]) != TILE_H:
            raise AssetError(f"{path}: tile {t['name']} has {len(t['rows'])} rows, needs {TILE_H}")
    if not any(t["id"] == 0 for t in tiles):
        raise AssetError(f"{path}: tile 0 (the empty tile) is required")
    return tiles


def parse_cap(path: Path, n: int, text: str, tiles: list[dict]) -> dict:
    """``cap <id> <FAMILY> <L|R|LR> [rows=a-b] [outline=n]``: the left end, right end, or both ends of a
    platform tile. The 8 rows of art follow; without them the cap is made from the family's art."""
    parts = text.split()
    if len(parts) < 4:
        raise AssetError(f"{path}:{n}: expected 'cap <id> <FAMILY> <L|R|LR> [rows=a-b] [outline=n]'")
    tid = _tile_id(path, n, parts[1])
    if any(t["id"] == tid for t in tiles):
        raise AssetError(f"{path}:{n}: duplicate tile id {tid}")
    fam = next((t for t in tiles if t["name"] == parts[2] and not t.get("family")), None)
    if fam is None:
        raise AssetError(f"{path}:{n}: cap of unknown tile {parts[2]!r} (define the tile first)")
    if parts[3] not in ("L", "R", "LR"):
        raise AssetError(f"{path}:{n}: cap kind must be L, R or LR, got {parts[3]!r}")
    name = f"{fam['name']}_{parts[3]}"
    if any(t["name"] == name for t in tiles):
        raise AssetError(f"{path}:{n}: {name} is defined twice")
    lo, hi, outline = None, None, 3
    for opt in parts[4:]:
        m = re.fullmatch(r"rows=([0-7])-([0-7])", opt)
        if m:
            lo, hi = int(m.group(1)), int(m.group(2))
            if lo > hi:
                raise AssetError(f"{path}:{n}: rows={lo}-{hi} is backwards")
        elif re.fullmatch(r"outline=[0-3]", opt):
            outline = int(opt[-1])
        else:
            raise AssetError(f"{path}:{n}: unknown cap option {opt!r}")
    return {
        "id": tid,
        "byte": tid | 0x80 if fam["byte"] & 0x80 else tid,
        "name": name,
        "char": None,
        "solid": fam["solid"],
        "oneway": fam["oneway"],
        "rows": [],
        "family": fam["name"],
        "cap": parts[3],
        "auto": (lo, hi, outline),  # cleared if the art is given
    }


def parse_dot(path: Path, n: int, text: str, tiles: list[dict]) -> dict:
    """``dot <id> <FAMILY>``: the plain tile with a dot in it. The 8 rows of art follow."""
    parts = text.split()
    if len(parts) != 3:
        raise AssetError(f"{path}:{n}: expected 'dot <id> <FAMILY>'")
    tid = _tile_id(path, n, parts[1])
    if any(t["id"] == tid for t in tiles):
        raise AssetError(f"{path}:{n}: duplicate tile id {tid}")
    fam = next((t for t in tiles if t["name"] == parts[2] and not t.get("family") and not t.get("dot_of")), None)
    if fam is None:
        raise AssetError(f"{path}:{n}: dot of unknown tile {parts[2]!r} (define the tile first)")
    name = f"{fam['name']}_DOT"
    if any(t["name"] == name for t in tiles):
        raise AssetError(f"{path}:{n}: {name} is defined twice")
    return {
        "id": tid,
        "byte": tid | 0x80 if fam["byte"] & 0x80 else tid,
        "name": name,
        "char": None,
        "solid": fam["solid"],
        "oneway": fam["oneway"],
        "rows": [],
        "dot_of": fam["name"],
    }


def parse_twin(path: Path, n: int, text: str, tiles: list[dict]) -> dict:
    """``twin <id> <FAMILY>``: the tile that goes on every odd screen row in place of the plain one, for art that is
    16 rows tall and so has to alternate from one tile of a stack to the next. The 8 rows of art follow."""
    parts = text.split()
    if len(parts) != 3:
        raise AssetError(f"{path}:{n}: expected 'twin <id> <FAMILY>'")
    tid = _tile_id(path, n, parts[1])
    if any(t["id"] == tid for t in tiles):
        raise AssetError(f"{path}:{n}: duplicate tile id {tid}")
    fam = next((t for t in tiles if t["name"] == parts[2] and not t.get("family") and not t.get("dot_of") and not t.get("twin_of")), None)
    if fam is None:
        raise AssetError(f"{path}:{n}: twin of unknown tile {parts[2]!r} (define the tile first)")
    name = f"{fam['name']}_B"
    if any(t["name"] == name for t in tiles):
        raise AssetError(f"{path}:{n}: {name} is defined twice (a tile has one twin)")
    return {
        "id": tid,
        "byte": tid | 0x80 if fam["byte"] & 0x80 else tid,
        "name": name,
        "char": None,
        "solid": fam["solid"],
        "oneway": fam["oneway"],
        "rows": [],
        "twin_of": fam["name"],
    }


def parse_frame(path: Path, n: int, text: str, tiles: list[dict]) -> dict:
    """``frame <id> <FAMILY> <SUFFIX>``: a picture of the tile that only the game puts on the screen, for an animation
    (the trampoline's rubber band sagging). It is called <FAMILY>_<SUFFIX>; the game treats it as the plain tile (it takes
    its flags and tile_canon maps it to it). The 8 rows of art follow."""
    parts = text.split()
    if len(parts) != 4 or not re.fullmatch(r"[A-Z][A-Z0-9_]*", parts[3]):
        raise AssetError(f"{path}:{n}: expected 'frame <id> <FAMILY> <SUFFIX>' (the suffix UPPER_CASE)")
    tid = _tile_id(path, n, parts[1])
    if any(t["id"] == tid for t in tiles):
        raise AssetError(f"{path}:{n}: duplicate tile id {tid}")
    fam = next((t for t in tiles if t["name"] == parts[2] and not t.get("frame_of") and not t.get("dot_of") and not t.get("twin_of")), None)
    if fam is None:
        raise AssetError(f"{path}:{n}: frame of unknown tile {parts[2]!r} (define the tile first)")
    name = f"{fam['name']}_{parts[3]}"
    if any(t["name"] == name for t in tiles):
        raise AssetError(f"{path}:{n}: {name} is defined twice")
    return {
        "id": tid,
        "byte": tid | 0x80 if fam["byte"] & 0x80 else tid,
        "name": name,
        "char": None,
        "solid": fam["solid"],
        "oneway": fam["oneway"],
        "rows": [],
        "frame_of": fam["name"],
    }


def auto_cap(rows: list[str], cap: str, lo: int | None, hi: int | None, outline: int) -> list[str]:
    """Round off the end(s) of a tile: the outermost pixel column becomes a solid ``outline`` edge, and the
    corners are cut. ``lo``..``hi`` is the range of rows to change (default: the rows that have any art)."""
    used = [y for y, r in enumerate(rows) if r != "0" * TILE_W]
    first, last = (used[0], used[-1]) if used else (0, TILE_H - 1)
    a = first if lo is None else lo
    b = last if hi is None else hi
    out = [list(r) for r in rows]
    for col in ([0] if "L" in cap else []) + ([TILE_W - 1] if "R" in cap else []):
        for y in range(a, b + 1):
            if y == b or (y == a and a == first):
                out[y][col] = "0"
            elif rows[y][col] != "0":
                out[y][col] = str(outline)
    return ["".join(r) for r in out]


# ----------------------------------------------------------------- font


def parse_font(path: Path) -> list[dict]:
    """Glyphs as {'char', 'id', 'rows'}; digits get ids 16-25, A-Z 32-57, the rest follow from 58."""
    glyphs: list[dict] = []
    cur: dict | None = None
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        text = raw.strip()
        if not text or _is_comment(raw):
            continue
        if text.startswith("glyph "):
            ch = raw.split(None, 1)[1].strip()
            if len(ch) != 1 or ch == " ":
                raise AssetError(f"{path}:{n}: 'glyph' needs one visible character, got {ch!r}")
            if ch.islower():
                raise AssetError(f"{path}:{n}: glyph {ch!r}: use uppercase letters (lowercase is the second colour)")
            if any(g["char"] == ch for g in glyphs):
                raise AssetError(f"{path}:{n}: duplicate glyph {ch!r}")
            cur = {"char": ch, "rows": []}
            glyphs.append(cur)
            continue
        if cur is None:
            raise AssetError(f"{path}:{n}: pixel row before any 'glyph' line")
        if not re.fullmatch(rf"[#.]{{{FONT_W}}}", text):
            raise AssetError(f"{path}:{n}: font rows are {FONT_W} characters of '#' and '.', got {text!r}")
        cur["rows"].append(text)
        if len(cur["rows"]) > FONT_H:
            raise AssetError(f"{path}:{n}: glyph {cur['char']!r} has more than {FONT_H} rows")
    for g in glyphs:
        if len(g["rows"]) != FONT_H:
            raise AssetError(f"{path}: glyph {g['char']!r} has {len(g['rows'])} rows, needs {FONT_H}")
    nxt = 58
    for g in glyphs:
        c = g["char"]
        if c.isdigit():
            g["id"] = 16 + int(c)
        elif "A" <= c <= "Z":
            g["id"] = 32 + ord(c) - 65
        else:
            g["id"] = nxt
            nxt += 1
        if g["id"] >= GLYPHS:
            raise AssetError(f"{path}: too many glyphs (no room for {c!r})")
    return glyphs


def font_charmap(glyphs: list[dict]) -> dict[str, int]:
    """Character -> screen byte. Lowercase letters give the same glyph with bit 7 set (COLOR3 for pixel value 3)."""
    cmap = {" ": 0}
    for g in glyphs:
        cmap[g["char"]] = g["id"]
        if g["char"].isalpha():
            cmap[g["char"].lower()] = g["id"] | 0x80
    return cmap


def tile_tables(tiles: list[dict]) -> tuple[list[int], list[int]]:
    """(tile_flags, tile_canon), both indexed by the byte stored on the screen.

    tile_flags: bit 0 solid, bit 1 one-way, bit 2 a tile with a dot in it. tile_canon: the tile that byte stands
    for (a platform end cap or a dotted tile stands for its plain tile, every other byte for itself), so the
    game's rules never need to know about caps and dots. A ``glow`` tile also has its byte + 128 in the tables: the
    same tile, which the game puts on the screen for a moment to make it flicker."""
    flags = [0] * 256
    canon = list(range(256))
    for t in tiles:
        flags[t["byte"]] = (F_SOLID if t["solid"] else 0) | (F_ONEWAY if t["oneway"] else 0) | (F_DOT if t.get("dot_of") else 0)
    for fam_byte, caps in cap_families(tiles).items():
        for byte in caps.values():
            canon[byte] = fam_byte
    for fam_byte, dotted in dot_families(tiles).items():
        canon[dotted] = fam_byte
    for fam_byte, twin in twin_families(tiles).items():
        canon[twin] = fam_byte
    for t in tiles:
        if t.get("frame_of"):  # an animation frame stands for its tile (or for the plain tile of the end cap it is a frame of)
            canon[t["byte"]] = next(f for f in tiles if f["name"] == t["frame_of"])["byte"]
        if t.get("glow"):  # the same tile in the other colour (bit 7): the game flips between the two (the teleporter charging)
            flags[t["byte"] | 0x80] = flags[t["byte"]]
            canon[t["byte"] | 0x80] = t["byte"]
    return flags, canon


def render_tile_flags(tiles: list[dict]) -> str:
    """The two tables of tile_tables() as an include file."""
    table, canon = tile_tables(tiles)
    return (
        "; Generated by tools/build_assets.py - do not edit.\ntile_flags:\n"
        + _bytes_block(table)
        + "\ntile_canon:\n"
        + _bytes_block(canon)
        + "\n"
    )


def cap_families(tiles: list[dict]) -> dict[int, dict[str, int]]:
    """{map byte of a plain tile: {'L': byte, 'R': byte, 'LR': byte}} for the tiles that have end caps."""
    by_name = {t["name"]: t for t in tiles if not t.get("family")}
    fams: dict[int, dict[str, int]] = {}
    for t in tiles:
        if t.get("family"):
            fams.setdefault(by_name[t["family"]]["byte"], {})[t["cap"]] = t["byte"]
    return fams


def dot_families(tiles: list[dict]) -> dict[int, int]:
    """{map byte of a plain tile: map byte of the same tile with a dot in it}."""
    by_name = {t["name"]: t for t in tiles}
    return {by_name[t["dot_of"]]["byte"]: t["byte"] for t in tiles if t.get("dot_of")}


def twin_families(tiles: list[dict]) -> dict[int, int]:
    """{map byte of a plain tile: map byte of its twin (the tile drawn on odd screen rows)}."""
    by_name = {t["name"]: t for t in tiles}
    return {by_name[t["twin_of"]]["byte"]: t["byte"] for t in tiles if t.get("twin_of")}


def apply_twins(data: list[int], twins: dict[int, int]) -> list[int]:
    """Swap the twin in for the plain tile on every odd screen row, so that a tile whose art is two tiles tall lines
    up with itself in a stack and along a diagonal run (each step of a diagonal is one row down)."""
    out = list(data)
    for i, b in enumerate(data):
        if (i // COLS) % 2 and b in twins:
            out[i] = twins[b]
    return out


def helix_rows(tiles: list[dict], name: str) -> list[int]:
    """The 16 rows (as screen bytes) of the thread of a chute tile: its own art, then its twin's, which the game
    scrolls down a stack of them (animate_chutes)."""
    by_name = {t["name"]: t for t in tiles}
    twin = by_name.get(f"{name}_B")
    if name not in by_name or twin is None or not twin.get("twin_of"):
        raise AssetError(f"the chute {name} needs a twin (a 'twin <id> {name}' entry in tiles.txt)")
    out = []
    for t in (by_name[name], twin):
        out += [sum(int(c) << (6 - 2 * x) for x, c in enumerate(row)) for row in t["rows"]]
    return out


def chute_frame(helix: list, tick: int, up: bool = False) -> tuple[list, list]:
    """The thread of a chute ``tick`` frames (50 Hz) into the game, as the game's animate_chutes draws it: every second
    frame it moves one row along the stack - down for a down chute (SLIDE_R), up for an up chute (``up``, SLIDE_L).
    Returns (the 8 rows of the plain tile, the 8 rows of its twin); ``helix`` is the 16 rows of the thread
    (helix_rows, or the rows as text). web/render.js has the same function."""
    ph = (tick >> 1) & 15
    if not up:
        ph ^= 15
    return [helix[(y + ph) & 15] for y in range(8)], [helix[(y + 8 + ph) & 15] for y in range(8)]


def render_helix(tiles: list[dict]) -> str:
    """helix_r / helix_l: the 16 rows of the down (SLIDE_R) and up (SLIDE_L) chute's thread, twice over (32 bytes each) so the game
    can read 8 rows (or the 8 after them) from any of the 16 starting places without wrapping."""
    out = ["; Generated by tools/build_assets.py - do not edit."]
    names = {t["name"] for t in tiles}
    for label, name in (("helix_r", "SLIDE_R"), ("helix_l", "SLIDE_L")):
        if name not in names:  # a tile set without chutes (the asset tests') has nothing to turn
            continue
        rows = helix_rows(tiles, name)
        out += [f"{label}:", _bytes_block(rows * 2, 16)]
    return "\n".join(out) + "\n"


def apply_dots(plain: list[int], capped: list[int], dots: dict[int, int], solid: set[int]) -> list[int]:
    """Put a dot in every second middle tile of each run of a dotted tile (the 2nd, 4th, ... tile of the run), so
    every platform with a middle has some. ``plain`` is the map before end caps, ``capped`` after. A tile only
    gets a dot when the player can stand on it: the two cells above must not be solid (callers also pass the spikes)
    and must be on screen."""
    out = list(capped)
    for r in range(3, ROWS):
        c = 0
        while c < COLS:
            b = plain[r * COLS + c]
            if b not in dots:
                c += 1
                continue
            start = c
            while c < COLS and plain[r * COLS + c] == b:
                c += 1
            for k in range(start + 1, c, 2):  # offsets 1, 3, 5, ...
                i = r * COLS + k
                if capped[i] != b:  # an end cap, never a dot
                    continue
                if plain[i - COLS] in solid or plain[i - 2 * COLS] in solid:
                    continue
                out[i] = dots[b]
    return out


def apply_caps(data: list[int], caps: dict[int, dict[str, int]]) -> list[int]:
    """Put the left/right/both-ends variant on every tile whose left or right neighbour is a different tile.
    The edges of the screen count as more of the same, so a floor that runs into a wall has no cap there."""
    out = list(data)
    for i, b in enumerate(data):
        variants = caps.get(b)
        if not variants:
            continue
        col = i % COLS
        left = col > 0 and data[i - 1] != b
        right = col < COLS - 1 and i + 1 < len(data) and data[i + 1] != b
        kind = "LR" if left and right else "L" if left else "R" if right else None
        if kind in variants:
            out[i] = variants[kind]
    return out


def render_font_include(glyphs: list[dict]) -> str:
    cmap = font_charmap(glyphs)
    out = [
        "; Generated by tools/build_assets.py - do not edit.",
        "; After this, .byte \"TEXT\" produces glyph ids (lowercase = second colour, $FF is never a glyph).",
    ]
    for ch, val in cmap.items():
        out.append(f"        .charmap {ord(ch)}, {val}")
    return "\n".join(out) + "\n"


# ----------------------------------------------------- tiles + font -> charset


def render_tiles(tiles: list[dict], font: list[dict] | None = None) -> tuple[str, str]:
    font = font or []
    consts = ["; Generated by tools/build_assets.py - do not edit."]
    for t in sorted(tiles, key=lambda t: t["byte"]):
        consts.append(f"T_{t['name']:<12} = {t['byte']}")
    glyphs = [[0] * TILE_H for _ in range(GLYPHS)]
    used = {}
    for t in tiles:
        used[t["id"]] = f"tile {t['name']}"
        for y, row in enumerate(t["rows"]):
            p = [int(c) for c in row]
            glyphs[t["id"]][y] = (p[0] << 6) | (p[1] << 4) | (p[2] << 2) | p[3]
    for g in font:
        if g["id"] in used:
            raise AssetError(f"font glyph {g['char']!r} (id {g['id']}) collides with {used[g['id']]}")
        used[g["id"]] = f"glyph {g['char']!r}"
        for line, src in enumerate(FONT_LINES):
            if src is None:
                continue
            bits = 0
            for x, ch in enumerate(g["rows"][src]):
                if ch == "#":
                    bits |= 3 << (6 - 2 * x)
            glyphs[g["id"]][line] = bits
        if g["char"] == "0":
            consts.append(f"T_{'DIGIT0':<12} = {g['id']}")
    flat = [b for g in glyphs for b in g]
    charset = ["; Generated by tools/build_assets.py - do not edit.", '        .segment "CHARSET"', _bytes_block(flat, 8)]
    return "\n".join(consts) + "\n", "\n".join(charset) + "\n"


# -------------------------------------------------------------- sprites


def parse_sprites(path: Path) -> list[tuple[str, list[int]]]:
    """(name, the 16 body rows) of each frame; see parse_sprite_frames."""
    return [(name, body) for name, body, _eyes, _third in parse_sprite_frames(path)]


def third_cells(text: str) -> int:
    """The missile byte of one row's third layer. A missile is a 2-bit-wide 'player' (one colour clock per bit at
    SIZEM=0), its bits shifted out with the high bit on the left. Missile k (HPOSM0..3 sit at HPOS, +2, +4, +6) reads
    bits 2k+1 and 2k of a byte of the missile page (M0 bits 1-0, M1 bits 3-2, M2 bits 5-4, M3 bits 7-6), so column c
    is bit 2*(c//2) + 1 - (c%2): every single pixel can be 'o'."""
    out = 0
    for c, ch in enumerate(text[:SPRITE_W]):
        if ch == "o":
            out |= 1 << (2 * (c // 2) + 1 - c % 2)
    return out


def third_pixels(byte: int) -> int:
    """A missile byte of a third layer (see third_cells) as a row of pixels, leftmost pixel in bit 7, like the body."""
    return sum(0x80 >> c for c in range(SPRITE_W) if byte >> (2 * (c // 2) + 1 - c % 2) & 1)


def parse_sprite_frames(path: Path) -> list[tuple[str, list[int], list[int], list[int]]]:
    """(name, body rows, eye rows, third rows) of each frame. A row is 8 characters, one per pixel:

      '#'  a pixel of the body (hardware Player 0, colour ``player`` of assets/palette.txt)
      'e'  a pixel of an eye (Player 3, colour ``eyes``; it sits behind the body, so it shows only where the body has none)
      'o'  a pixel of the third colour: the four missiles, used as a fifth 8-clock-wide sprite whose colour is the
           playfield colour 3 (``ice`` in the palette file). It sits behind the body and the eyes, so it shows through
           their holes (and in front of the background). Every single pixel can be 'o' (a missile is a 2-bit-wide
           player; see third_cells)
      '.'  nothing (the playfield shows through)

    A pixel is one character, so it is one of these (no pixel is both body and third): where a frame wants the third
    colour the body and eyes must have a hole, which is exactly what an 'o' is. Third rows are the missile bytes."""
    frames: list[tuple[str, list[int], list[int], list[int]]] = []
    name, rows, eyes, third = None, [], [], []

    def close(lineno: int) -> None:
        if name is None:
            return
        if len(rows) != SPRITE_H:
            raise AssetError(f"{path}:{lineno}: frame {name} has {len(rows)} rows, needs {SPRITE_H}")
        frames.append((name, rows[:], eyes[:], third[:]))

    last = 0
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        text = raw.strip()
        last = n
        if not text or _is_comment(raw):
            continue
        if text.startswith("frame "):
            close(n)
            name, rows, eyes, third = text.split(None, 1)[1], [], [], []
            continue
        if not re.fullmatch(rf"[#.eo]{{{SPRITE_W}}}", text):
            raise AssetError(f"{path}:{n}: sprite rows are {SPRITE_W} characters of '#', 'e', 'o' and '.', got {text!r}")
        if name is None:
            raise AssetError(f"{path}:{n}: sprite row before any 'frame' line")
        third.append(third_cells(text))
        rows.append(sum(0x80 >> i for i, c in enumerate(text) if c == "#"))
        eyes.append(sum(0x80 >> i for i, c in enumerate(text) if c == "e"))
    close(last)
    if not frames:
        raise AssetError(f"{path}: no frames")
    return frames


def pack_mask(rows: list[int]) -> list[int]:
    """A 16-bit mask (bit 0 = row 0, low byte first) and the rows that are not zero. Blank rows are not stored:
    the drawer writes a zero for a clear bit. The body frames stay dense; only the eyes and the third colour,
    which are mostly blank, use this."""
    mask = 0
    data: list[int] = []
    for i, b in enumerate(rows):
        if b:
            mask |= 1 << i
            data.append(b)
    return [mask & 0xFF, (mask >> 8) & 0xFF, *data]


def render_sprites(frames: list[tuple[str, list[int], list[int], list[int]]]) -> str:
    out = ["; Generated by tools/build_assets.py - do not edit.", f"SPR_COUNT = {len(frames)}", "spr_frames:"]
    for name, rows, _eyes, _third in frames:
        out.append(f"        ; {name}")
        out.append(_bytes_block(rows, SPRITE_H))
    out.append("spr_eyes:")
    for i, (name, _rows, eyes, _third) in enumerate(frames):
        out.append(f"eye_{i}:                ; {name}")
        out.append(_bytes_block(pack_mask(eyes)))
    out.append("spr_elo: .byte " + ",".join(f"<eye_{i}" for i in range(len(frames))))
    out.append("spr_ehi: .byte " + ",".join(f">eye_{i}" for i in range(len(frames))))
    out.append("spr_third:             ; the missile page (see third_cells)")
    for i, (name, _rows, _eyes, third) in enumerate(frames):
        out.append(f"third_{i}:              ; {name}")
        out.append(_bytes_block(pack_mask(third)))
    out.append("spr_tlo: .byte " + ",".join(f"<third_{i}" for i in range(len(frames))))
    out.append("spr_thi: .byte " + ",".join(f">third_{i}" for i in range(len(frames))))
    return "\n".join(out) + "\n"


# --------------------------------------------------------------- levels


def blade_runs(rows: list[str]) -> tuple[list[tuple[int, int, int | None]], list[str]]:
    """The blade hazards in a level, in reading order, and what is wrong with them.

    A blade is exactly BLADE_W (7) tiles. ``B`` in every tile, or a digit ``0``-``7`` in the middle tile: that many
    half-seconds after the first blade. No digit means the same timing as the first. ``off`` is that digit, or None.
    """
    runs: list[tuple[int, int, int | None]] = []
    problems: list[str] = []
    for r, line in enumerate(rows):
        c = 0
        while c < len(line):
            if line[c] != BLADE_CH and line[c] not in BLADE_DIGIT:
                c += 1
                continue
            a = c
            while c < len(line) and (line[c] == BLADE_CH or line[c] in BLADE_DIGIT):
                c += 1
            chunk = line[a:c]
            digits = [i for i, ch in enumerate(chunk) if ch != BLADE_CH]
            where = f"column {a}, row {r}"
            if r == 0:
                problems.append(f"the blades at {where} are on the score row")
            elif len(chunk) != BLADE_W:
                problems.append(f"the blades at {where} are {len(chunk)} tiles wide: blades are always {BLADE_W} tiles")
            elif digits != [] and digits != [BLADE_W // 2]:
                problems.append(f"the blades at {where}: the delay digit goes in the middle tile (0 to 7 half-seconds, or none)")
            else:
                runs.append((a, r, None if not digits else int(chunk[BLADE_W // 2])))
    if len(runs) > MAX_BLADES:
        problems.append(f"{len(runs)} blade hazards, at most {MAX_BLADES} per level")
    return runs, problems


def slide_runs(grid: list[str]) -> tuple[list[tuple[int, int, int, int, int]], list[str]]:
    """Sliding platforms, in the order the game stores them.

    A horizontal line of the same character (`r` right, `l` left, `d` down, `u` up) is one platform,
    a vertical line is one, and a single cell is a row of one. Each record is
    (column, row, length, direction, horizontal)."""
    seen = [[False] * COLS for _ in range(ROWS)]
    runs: list[tuple[int, int, int, int, int]] = []
    problems: list[str] = []

    def take(cells: list[tuple[int, int]], horiz: bool) -> None:
        c, r = cells[0]
        for x, y in cells:
            seen[y][x] = True
        if any(y == 0 for _, y in cells):
            problems.append(f"the sliding platform at column {c}, row {r} is on the score row")
            return
        if len(cells) > MAX_SLIDE_LEN:
            problems.append(
                f"the sliding platform at column {c}, row {r} is {len(cells)} tiles long: at most {MAX_SLIDE_LEN}"
            )
            return
        runs.append((c, r, len(cells), SLIDE_DIR[grid[r][c]], 1 if horiz else 0))

    for r, line in enumerate(grid):
        c = 0
        while c < COLS:
            ch = line[c] if c < len(line) else "."
            if ch not in SLIDE_DIR:
                c += 1
                continue
            a = c
            while c < COLS and c < len(line) and line[c] == ch:
                c += 1
            if c - a >= 2:
                take([(x, r) for x in range(a, c)], True)
    for c in range(COLS):
        r = 0
        while r < ROWS:
            line = grid[r]
            ch = line[c] if c < len(line) else "."
            if ch not in SLIDE_DIR or seen[r][c]:
                r += 1
                continue
            a = r
            while r < ROWS and c < len(grid[r]) and grid[r][c] == ch and not seen[r][c]:
                r += 1
            if r - a >= 2:
                take([(c, y) for y in range(a, r)], False)
    for r, line in enumerate(grid):
        for c in range(min(COLS, len(line))):
            if line[c] in SLIDE_DIR and not seen[r][c]:
                take([(c, r)], True)
    if len(runs) > MAX_SLIDES:
        problems.append(f"{len(runs)} sliding platforms, at most {MAX_SLIDES} per level")
    return runs, problems


LINKS_MARK = "links:"  # in a level file, this line starts the link layer: 24 more rows of 40 characters
LINK_GROUPS = 8  # the digits 1-8 (and the letters A-H for a falling part released by that group)
MAX_BUTTONS = 8
MAX_LINKS = 24  # entries in one level's link table
MAX_GRAVITY = 8  # falling parts per level
LINK_CHARS = "." + "12345678" + "ABCDEFGH"
LINK_TARGETS = "Xv" + "".join(SLIDE_DIR)  # what a digit may sit on besides a button: a bomb block, a vanishing block, a sliding platform
GRAVITY_TILES = "#=WHS~o^" + "}>)]{<(["  # what a falling part may be made of (not items, doors, blades, buttons, teleporters, trampolines, chutes ...)
LINK_ARM, LINK_SLIDE, LINK_FALL = 0, 1, 2  # entry types of the link table


def split_links(lines: list[str]) -> tuple[list[str], list[str] | None]:
    """The map rows, and the link layer's rows if the file has the ``links:`` line."""
    if LINKS_MARK in lines:
        i = lines.index(LINKS_MARK)
        return lines[:i], lines[i + 1:]
    return lines, None


def link_layer(grid: list[str], layer: list[str] | None, slides: list[tuple[int, int, int, int, int]]) -> tuple[dict, list[str]]:
    """Compile the link layer: which buttons there are, what each group does, which parts fall.

    A digit 1-8 over a button tile (``_``) puts that run of the button in that group. The same digit over a bomb block,
    a vanishing block or a sliding platform makes the group set it off (bombs and vanishing blocks by horizontal run, a
    sliding platform as a whole). A letter A-H over tiles marks a falling part released by group 1-8: each part (a
    4-connected set of one letter) must be a full rectangle of tiles that can fall. A slide a button controls no longer
    moves when a jump crosses it.

    Returns ({buttons: (column, row, length, group)..., links: (type, group, a, b, c)..., gravs: (column, row, w, h)...,
    linked: set of slide indices}, problems)."""
    out: dict = {"buttons": [], "links": [], "gravs": [], "linked": set()}
    problems: list[str] = []
    if layer is None:
        return out, problems
    if len(layer) != ROWS:
        return out, [f"the link layer has {len(layer)} rows, needs {ROWS}"]
    for r, line in enumerate(layer):
        if len(line) != COLS:
            return out, [f"link layer row {r} is {len(line)} wide, needs {COLS}"]
        for c, ch in enumerate(line):
            if ch not in LINK_CHARS:
                return out, [f"unknown link character {ch!r} at row {r}, column {c}"]

    def at(c: int, r: int) -> tuple[str, str]:
        return grid[r][c], layer[r][c]

    # buttons: horizontal runs of one group
    for r in range(ROWS):
        c = 0
        while c < COLS:
            ch, lk = at(c, r)
            if ch != "_":
                c += 1
                continue
            a = c
            while c < COLS and at(c, r) == ("_", lk):
                c += 1
            if lk.isdigit():
                out["buttons"].append((a, r, c - a, int(lk) - 1))
    if len(out["buttons"]) > MAX_BUTTONS:
        problems.append(f"{len(out['buttons'])} buttons, at most {MAX_BUTTONS} per level")
    # targets: bomb and vanishing runs, sliding platforms
    for r in range(ROWS):
        for c in range(COLS):
            ch, lk = at(c, r)
            if lk.isdigit() and ch != "_" and ch not in LINK_TARGETS:
                problems.append(f"the link {lk} at row {r}, column {c} is not on a button, a bomb block, a vanishing block or a sliding platform")
        c = 0
        while c < COLS:
            ch, lk = at(c, r)
            if not (lk.isdigit() and ch in "Xv"):
                c += 1
                continue
            a = c
            while c < COLS and at(c, r)[0] in "Xv" and at(c, r)[1] == lk:
                c += 1
            out["links"].append((LINK_ARM, int(lk) - 1, a, r, c - a))
    for i, (c0, r0, length, d, h) in enumerate(slides):
        cells = [(c0 + k, r0) if h else (c0, r0 + k) for k in range(length)]
        groups = {layer[r][c] for c, r in cells if layer[r][c].isdigit()}
        if len(groups) > 1:
            problems.append(f"the sliding platform at column {c0}, row {r0} has more than one link number")
        elif groups:
            out["links"].append((LINK_SLIDE, int(groups.pop()) - 1, i, 0, 0))
            out["linked"].add(i)
    # falling parts
    seen = [[False] * COLS for _ in range(ROWS)]
    for r in range(ROWS):
        for c in range(COLS):
            ch, lk = at(c, r)
            if not lk.isalpha() or seen[r][c]:
                continue
            stack, cells = [(c, r)], []
            seen[r][c] = True
            while stack:
                x, y = stack.pop()
                cells.append((x, y))
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < COLS and 0 <= ny < ROWS and not seen[ny][nx] and layer[ny][nx] == lk:
                        seen[ny][nx] = True
                        stack.append((nx, ny))
            xs = [x for x, _ in cells]
            ys = [y for _, y in cells]
            c0, c1, r0, r1 = min(xs), max(xs), min(ys), max(ys)
            if len(cells) != (c1 - c0 + 1) * (r1 - r0 + 1):
                problems.append(f"the falling part at column {c0}, row {r0} must be a full rectangle")
                continue
            bad = next(((x, y) for x, y in cells if grid[y][x] not in GRAVITY_TILES), None)
            if bad:
                problems.append(f"the falling part at column {c0}, row {r0} has a tile that cannot fall ({grid[bad[1]][bad[0]]!r} at row {bad[1]}, column {bad[0]})")
                continue
            if r0 == 0:
                problems.append(f"the falling part at column {c0}, row {r0} is on the score row")
                continue
            out["links"].append((LINK_FALL, ord(lk) - 65, len(out["gravs"]), 0, 0))
            out["gravs"].append((c0, r0, c1 - c0 + 1, r1 - r0 + 1))
    if len(out["gravs"]) > MAX_GRAVITY:
        problems.append(f"{len(out['gravs'])} falling parts, at most {MAX_GRAVITY} per level")
    if len(out["links"]) > MAX_LINKS:
        problems.append(f"{len(out['links'])} link entries, at most {MAX_LINKS} per level (a bomb or vanishing block counts once for each separate run)")
    return out, problems


# A level file's header may carry two lines for the build ('#!' lines are comments to everything else):
#     #! number: 3      where the level comes in the game: every build plays its levels from the lowest number to the highest
#     #! cart: yes      whether the cartridge has this level (the disk and the .xex always have every level)
# Without a number the level takes the last number in its file name (level12 is 12; no digits is 999); without 'cart' it is left out.
LEVEL_NUMBER_RE = re.compile(r"\d{1,3}(\.\d{1,2})?")  # 0 - 999.99, so a level can be slipped between two others (2.5)
LEVEL_META_RE = re.compile(r"^#!\s*(number|cart)\s*:\s*(.*?)\s*$", re.IGNORECASE)
DEFAULT_LEVEL_NUMBER = 999.0
YES, NO = ("yes", "true", "1"), ("no", "false", "0")


def default_number(name: str) -> float:
    found = re.findall(r"\d+", name)
    return float(found[-1]) if found and float(found[-1]) <= 999 else DEFAULT_LEVEL_NUMBER


def level_meta(text: str, name: str, where: str | None = None) -> dict:
    """The number and the cartridge flag of a level file's text: {"number", "cart", "numbered"} (numbered: the file says so)."""
    where = where or f"{name}.txt"
    meta = {"number": default_number(name), "cart": False, "numbered": False}
    seen: set[str] = set()
    for line in text.splitlines():
        m = LEVEL_META_RE.match(line.strip())
        if not m:
            continue
        key, value = m.group(1).lower(), m.group(2)
        if key in seen:
            raise AssetError(f"{where}: '#! {key}:' is there twice")
        seen.add(key)
        if key == "number":
            if not LEVEL_NUMBER_RE.fullmatch(value):
                raise AssetError(f"{where}: '#! number: {value}' is not a number from 0 to 999.99 (at most two decimals)")
            meta["number"], meta["numbered"] = float(value), True
        else:
            if value.lower() not in YES + NO:
                raise AssetError(f"{where}: '#! cart: {value}' should say yes or no")
            meta["cart"] = value.lower() in YES
    return meta


def format_number(n: float) -> str:
    return f"{n:g}"


def name_key(name: str) -> list:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name)]


def level_key(lv: dict) -> tuple:
    """How levels are ordered: by number, and by file name among equal numbers."""
    return (lv["number"], name_key(lv["name"]))


def parse_level(path: Path, tile_chars: dict[str, int], solid_bytes: set[int] | None = None,
                caps: dict[int, dict[str, int]] | None = None, text: str | None = None,
                dots: dict[int, int] | None = None, door: tuple[int, ...] | None = None,
                twins: dict[int, int] | None = None, teleport: tuple[int, int] | None = None) -> dict:
    """Compile one level file (or `text`, with `path` only naming it in messages). ``dots`` maps a platform tile
    to its dotted twin; ``twins`` maps a tile to the one drawn in its place on odd rows; ``teleport`` is the bytes of the two
    teleport tiles (``teleport_bytes``: TELEPORT, TELEPORT_ONCE); ``door`` is the bytes of the six tiles of the exit door (see ``door_bytes``). A ``D`` in the map
    is the door's bottom left tile; the compiler fills in the other five."""
    solid_bytes = solid_bytes if solid_bytes is not None else {1}
    if text is None:
        text = path.read_text(encoding="utf-8")
    meta = level_meta(text, path.stem, str(path))
    grid = [line.rstrip("\n") for line in text.splitlines() if line.strip() and not _is_comment(line)]
    # Lines starting with '#' are map rows (walls); header comments start with '# '.
    grid, layer = split_links(grid)
    if len(grid) != ROWS:
        raise AssetError(f"{path}: has {len(grid)} map rows, needs {ROWS}")
    data, spawn, peg_marks = [], None, []
    for r, line in enumerate(grid):
        if len(line) != COLS:
            raise AssetError(f"{path}: row {r} is {len(line)} wide, needs {COLS}")
        for c, ch in enumerate(line):
            if ch == "@":
                if spawn is not None:
                    raise AssetError(f"{path}: more than one '@' start (second at row {r}, column {c})")
                spawn = (c, r)
                data.append(0)
                continue
            if ch in ("p", "q"):
                peg_marks.append((c, r, 1 if ch == "q" else 0))
                data.append(0)
                continue
            if ch in SLIDE_DIR:
                data.append(tile_chars["#"])  # the same brick as a normal platform; the trap is that it slides
                continue
            if ch in BLADE_DIGIT:
                data.append(tile_chars.get(BLADE_CH, 0))
                continue
            if ch not in tile_chars:
                raise AssetError(f"{path}: unknown character {ch!r} at row {r}, column {c}")
            data.append(tile_chars[ch])
    if spawn is None:
        raise AssetError(f"{path}: no '@' player start")
    blades, blade_problems = blade_runs(grid)
    if blade_problems:
        raise AssetError(f"{path}: {blade_problems[0]}")
    slides, slide_problems = slide_runs(grid)
    if slide_problems:
        raise AssetError(f"{path}: {slide_problems[0]}")
    link, link_problems = link_layer(grid, layer, slides)
    if link_problems:
        raise AssetError(f"{path}: {link_problems[0]}")
    stars = sum(1 for b in data if b == tile_chars.get("*", -1))
    if stars == 0:
        raise AssetError(f"{path}: no items ('*') to collect")
    doors = []
    if door is not None:
        for i, b in enumerate(data):
            if b == door[0]:
                c, r = i % COLS, i // COLS
                cells = [i + dc - dr * COLS for dc, dr in DOOR_CELLS]
                if c + 1 >= COLS or r < 3 or any(data[k] != 0 for k in cells[1:]):
                    raise AssetError(
                        f"{path}: the door at row {r}, column {c} needs an empty space above and to the right of it "
                        f"({DOOR_W} columns by {DOOR_H} rows, not touching the score row or the screen edge)"
                    )
                doors.append((c, r))
        if not doors:
            raise AssetError(f"{path}: no exit door ('D')")
        for c, r in doors:
            for tile, (dc, dr) in zip(door, DOOR_CELLS):
                data[(r - dr) * COLS + c + dc] = tile
    if teleport is not None:
        kinds = {(i % COLS, i // COLS): teleport.index(b) for i, b in enumerate(data) if b in teleport}
        blocking = set(solid_bytes) | ({tile_chars["^"]} if "^" in tile_chars else set())
        problems = teleport_problems(kinds, lambda c, r: data[r * COLS + c] in blocking)
        if problems:
            raise AssetError(f"{path}: {problems[0]}")
    platform = platform_bytes(tile_chars, solid_bytes, door)
    pegs = [(*peg_for(path, data, c, r, solid_bytes, platform), kind) for c, r, kind in peg_marks]
    if len(pegs) > MAX_PEGS:
        raise AssetError(f"{path}: {len(pegs)} pegs, at most {MAX_PEGS} per level")
    plain = data
    if caps:
        data = apply_caps(plain, caps)
    ndots = 0
    if dots:
        # no dot where standing to eat it would put the player in spikes
        data = apply_dots(plain, data, dots, set(solid_bytes or ()) | ({tile_chars['^']} if '^' in tile_chars else set()))
        ndots = sum(1 for b in data if b in dots.values())
    if stars + ndots > MAX_COLLECT:
        raise AssetError(f"{path}: {stars} items and {ndots} dots is too much to collect (at most {MAX_COLLECT} in all)")
    if twins:
        data = apply_twins(data, twins)
    data += [0] * (LEVEL_BYTES - len(data))
    return {"name": path.stem, "number": meta["number"], "cart": meta["cart"], "numbered": meta["numbered"],
            "data": data, "spawn": spawn, "items": stars + ndots, "stars": stars, "dots": ndots,
            "doors": doors, "pegs": pegs, "blades": blades, "slides": slides,
            "buttons": link["buttons"], "links": link["links"], "gravs": link["gravs"], "linked": sorted(link["linked"])}


def platform_bytes(tile_chars: dict[str, int], solid: set[int], door: tuple[int, ...] | None) -> set[int]:
    """The map bytes that count as part of a platform when a peg looks along the line under its feet: every tile you
    can put in a map (bricks, one-way platforms, stairs, belts, ice, rollers, bomb and vanishing blocks, spikes, ladders,
    chutes, walls, ...) except empty space, items and the exit door's pieces. What the tile is makes no difference."""
    skip = {tile_chars.get(".", 0), tile_chars.get("*", -1)} | set(door or ())
    return (set(tile_chars.values()) | set(solid)) - skip


def peg_for(path: Path, data: list[int], c: int, r: int, solid: set[int],
            platform: set[int] | None = None) -> tuple[int, int, int, int, int]:
    """A peg ('p') sits on a platform and sweeps the whole of it: the run of tiles of any kind (``platform``: see
    platform_bytes; default just the solid ones) on the line under it, from the gap before to the gap after, however
    many belts, steps, spikes or chutes are in it. Only a solid tile in the peg's own row ends the run (a wall).

    Returns (x, y, min x, max x, direction) in pixels: it starts at the end of the block nearer the
    marker and moves towards the other end (direction +1 right, 255 left).
    """
    platform = platform if platform is not None else solid
    if r + 1 >= ROWS or data[(r + 1) * COLS + c] not in platform:
        raise AssetError(f"{path}: peg at row {r}, column {c} needs a platform tile under it")

    def free(col: int) -> bool:  # the platform continues, and the peg has room above it
        return 0 <= col < COLS and data[(r + 1) * COLS + col] in platform and data[r * COLS + col] not in solid

    lo = hi = c
    while free(lo - 1):
        lo -= 1
    while free(hi + 1):
        hi += 1
    if lo == hi:
        raise AssetError(f"{path}: peg at row {r}, column {c} has a platform only one tile wide")
    if c - lo <= hi - c:
        return lo * 4, r * 8, lo * 4, hi * 4, 1
    return hi * 4, r * 8, lo * 4, hi * 4, 255


def rle_zeros(data: list[int]) -> list[int]:
    """Zero-run encoding of a playfield. A 0 is followed by how many zeros to write (1-255); any other byte is itself.
    The 64 bytes of padding past the 960-byte screen are not stored."""
    out: list[int] = []
    i, n = 0, len(data)
    while i < n:
        if data[i] == 0:
            count = 0
            while i < n and data[i] == 0 and count < 255:
                i += 1
                count += 1
            out.extend((0, count))
        else:
            out.append(data[i])
            i += 1
    return out


def unpack_rle(data: list[int] | bytes, n: int = 960) -> list[int]:
    """Inverse of rle_zeros. Stops at exactly n bytes."""
    src = list(data)
    out: list[int] = []
    i = 0
    while len(out) < n:
        b = src[i]
        i += 1
        if b == 0:
            count = src[i]
            i += 1
            out.extend([0] * count)
        else:
            out.append(b)
    if len(out) != n:
        raise ValueError(f"zero-run encoding expanded to {len(out)} bytes, wanted {n}")
    return out


# The maps live at $0700-$1EDF (segment LEVELS, cfg/atari-xex.cfg). The level tables (one byte a level, 13 of them) go there
# too; maps that no longer fit are written to LEVELS2, which the linker puts after the code and read-only data (about 3 KB
# of the code area is otherwise unused). A level is never split, and the tables hold each one's address, so the game
# cannot tell where a map is.
LEVELS_CAP = 0x17E0
LEVELS_HI_CAP = 0x0B50      # the room above the title song: $A800-$B34F (the song's variables are at $B350)
LEVEL_TABLES = 13


def level_size(lv: dict) -> int:
    """The bytes render_levels writes for one level: its zero-run map and its tables."""
    return (len(rle_zeros(lv["data"][:960])) + 2 + 1 + 6 * len(lv["pegs"]) + 1 + 3 * len(lv["blades"]) + 1 + 3 * len(lv["slides"])
            + 1 + 4 * len(lv["buttons"]) + 1 + 4 * len(lv["links"]) + 1 + 4 * len(lv["gravs"]))


def _level_body(lv: dict) -> list[str]:
    n = lv["name"]
    return [
        f"{n}:",
        _bytes_block(rle_zeros(lv["data"][:960])),
        f"{n}_spawn:",
        f"        .byte {lv['spawn'][0]},{lv['spawn'][1]}",
        f"{n.upper()}_ITEMS = {lv['items']}",
        f"{n}_pegs:",
        f"        .byte {len(lv['pegs'])}" + "".join(f",{x},{y},{lo},{hi},{d},{k}" for x, y, lo, hi, d, k in lv["pegs"]),
        f"{n}_blades:",
        f"        .byte {len(lv['blades'])}" + "".join(
            f",{c},{r},{255 if off is None else off}" for c, r, off in lv["blades"]
        ),
        f"{n}_slides:",
        f"        .byte {len(lv['slides'])}" + "".join(
            f",{c},{r},{length | (d << 4) | (h << 6) | (128 if i in lv['linked'] else 0)}" for i, (c, r, length, d, h) in enumerate(lv["slides"])
        ),
        f"{n}_links:",
        f"        .byte {len(lv['buttons'])}" + "".join(f",{c},{r},{length},{g}" for c, r, length, g in lv["buttons"]),
        f"        .byte {len(lv['links'])}" + "".join(f",{(t << 4) | g},{x},{y},{z}" for t, g, x, y, z in lv["links"]),
        f"        .byte {len(lv['gravs'])}" + "".join(f",{c},{r},{w},{h}" for c, r, w, h in lv["gravs"]),
    ]


_LEVEL_PARTS = ("pegs", "blades", "slides", "links")


def _tables(levels: list[dict], addr) -> list[str]:
    """The level tables. ``addr(label)`` is the assembler expression for the address the game finds that label at."""
    names = [lv["name"] for lv in levels]

    def lo(label: str) -> str:
        e = addr(label)
        return f"<({e})" if " " in e else f"<{e}"

    def hi(label: str) -> str:
        e = addr(label)
        return f">({e})" if " " in e else f">{e}"

    out = [
        f"LEVEL_COUNT = {len(levels)}",
        "level_lo:    .byte " + ",".join(lo(n) for n in names),
        "level_hi:    .byte " + ",".join(hi(n) for n in names),
        "level_items: .byte " + ",".join(f"{n.upper()}_ITEMS" for n in names),
    ]
    for key, label in zip(("pg", "bl", "sl", "lk"), _LEVEL_PARTS):
        out.append(f"level_{key}_lo: .byte " + ",".join(lo(f"{n}_{label}") for n in names))
        out.append(f"level_{key}_hi: .byte " + ",".join(hi(f"{n}_{label}") for n in names))
    out += [
        "level_sx:    .byte " + ",".join(str(lv["spawn"][0] * 4) for lv in levels),  # start px
        "level_sy:    .byte " + ",".join(str(lv["spawn"][1] * 8) for lv in levels),  # start py
    ]
    return out


def render_levels(levels: list[dict], cap: int = LEVELS_CAP, hi_cap: int = LEVELS_HI_CAP) -> str:
    """The .xex's levels. The maps go to $0700 (LEVELS, with the tables) until the next does not fit, then to the room above
    the title song (LEVELS_HI), then after the code (LEVELS2, which has no limit of its own: the linker says if the code
    and the levels together are too much). A level is never split, and once the maps have moved on they do not come back."""
    out = ["; Generated by tools/build_assets.py - do not edit.",
           "; Each map is the 960-byte playfield in zero-run encoding (see rle_zeros), then its spawn and pegs."]
    areas = [("LEVELS", cap - LEVEL_TABLES * len(levels), ""),
             ("LEVELS_HI", hi_cap, "no more room at $0700: these go above the title song"),
             ("LEVELS2", None, "no more room there either: these follow the code")]
    area, room = 0, areas[0][1]
    for lv in levels:
        size = level_size(lv)
        while room is not None and size > room:
            area += 1
            room = areas[area][1]
            out.append(f'        .segment "{areas[area][0]}"          ; {areas[area][2]}')
        if room is not None:
            room -= size
        out += _level_body(lv)
    if area:
        out.append('        .segment "LEVELS"')
    out += _tables(levels, lambda label: label)
    return "\n".join(out) + "\n"


def select_levels(levels: list[dict], names: list[str]) -> list[dict]:
    """The levels called ``names`` (file names, with or without .txt) out of ``levels`` (already in play order): the ones a
    cartridge is built with when it is not left to the levels' own cart flags. They keep their play order, whatever order the names are in."""
    by_name = {lv["name"]: lv for lv in levels}
    wanted: list[str] = []
    for raw in names:
        name = raw.strip()
        name = name[:-4] if name.endswith(".txt") else name
        if not name:
            continue
        if name not in by_name:
            raise AssetError(f"no level called {name!r} in assets/levels/ (there are: {', '.join(by_name)})")
        if name in wanted:
            raise AssetError(f"level {name!r} is listed twice")
        wanted.append(name)
    if not wanted:
        raise AssetError("no levels selected")
    return [lv for lv in levels if lv["name"] in wanted]


# The cartridge (src/main.s with CART, tools/mkcart.py). The levels are not in RAM: each sits in a ROM bank (8 KB, seen at
# $A000-$BFFF), and the game copies the one it needs into LEVEL_BUF when it starts that level. The tables are as if the
# level were already there, so every routine that reads a level reads it from the buffer, as it does from $0700 without the
# cartridge. A level is never split between banks.
CART_BANK_SIZE = 0x2000
CART_FIRST_LEVEL_BANK = 5      # banks 0 (boot), 1 (title song, picture, character set), 2-4 (the program) come first
CART_LEVEL_BANKS = 10          # banks 5-14; bank 15 is a second copy of the boot bank
# The tables of the levels (LEVEL_TABLES bytes each, and 5 more that say which bank, where in it and how long) are in RAM, in the
# read-only data after the code: the 16 KB at $2000 have room for this many bytes of them (the program takes the rest, with some
# left over to grow into: tests/test_cart.py checks it still fits).
CART_TABLE_BYTES = LEVEL_TABLES + 5
CART_TABLE_ROOM = 2400
CART_MAX_LEVELS = min(255, CART_TABLE_ROOM // CART_TABLE_BYTES)   # (the level number the game counts is one byte)


def cart_pack(sizes: list[int], names: list[str] | None = None) -> list[int]:
    """The level bank (0-9) of each level when levels of these sizes go into banks in this order, none split between two banks.
    Raises AssetError when they do not fit: too many levels for the tables, or no room left in the banks."""
    if len(sizes) > CART_MAX_LEVELS:
        raise AssetError(f"{len(sizes)} levels do not fit the cartridge: the game keeps a table entry of {CART_TABLE_BYTES} bytes for "
                         f"each in RAM, which has room for {CART_MAX_LEVELS}")
    banks: list[int] = []
    bank, used = -1, CART_BANK_SIZE
    for i, size in enumerate(sizes):
        label = names[i] if names else f"level {i + 1}"
        if size > CART_BANK_SIZE:
            raise AssetError(f"{label} is {size} bytes: more than a cartridge bank holds")
        if used + size > CART_BANK_SIZE:
            bank, used = bank + 1, 0
            if bank >= CART_LEVEL_BANKS:
                raise AssetError(f"{len(sizes)} levels do not fit the cartridge's {CART_LEVEL_BANKS} level banks "
                                 f"({label} is the first with no room)")
        used += size
        banks.append(bank)
    return banks


def cart_fits(sizes: list[int]) -> bool:
    try:
        cart_pack(sizes)
    except AssetError:
        return False
    return True


def cart_levels(levels: list[dict]) -> list[dict]:
    """The levels marked ``#! cart: yes``, in play order (``levels`` already is)."""
    return [lv for lv in levels if lv["cart"]]


def render_levels_cart(levels: list[dict]) -> str:
    out = ["; Generated by tools/build_assets.py - do not edit. The cartridge's levels: one segment (LVB0, LVB1, ...) a bank."]
    packed = cart_pack([level_size(lv) for lv in levels], [lv["name"] for lv in levels])
    banks: list[int] = []
    last = -1
    for lv, bank in zip(levels, packed):
        if bank != last:
            out.append(f'        .segment "LVB{bank}"')
            last = bank
        banks.append(CART_FIRST_LEVEL_BANK + bank)
        out += _level_body(lv) + [f"{lv['name']}_end:"]
    names = [lv["name"] for lv in levels]
    out.append('        .segment "RODATA"')
    out += _tables(levels, lambda label: f"LEVEL_BUF + {label} - {label.split('_')[0]}")
    out += [
        "level_bank:   .byte " + ",".join(map(str, banks)),
        "level_src_lo: .byte " + ",".join(f"<{n}" for n in names),
        "level_src_hi: .byte " + ",".join(f">{n}" for n in names),
        "level_len_lo: .byte " + ",".join(f"<({n}_end - {n})" for n in names),
        "level_len_hi: .byte " + ",".join(f">({n}_end - {n})" for n in names),
    ]
    return "\n".join(out) + "\n"


# ------------------------------------------------------------- teleporters

MAX_TELEPORT_GROUP = 64  # the game's flood fill keeps one stack entry per tile of a group of teleport tiles
TELEPORT_NAMES = ["TELEPORT", "TELEPORT_ONCE"]


def teleport_bytes(tiles: list[dict]) -> tuple[int, int] | None:
    """The map bytes of TELEPORT and TELEPORT_ONCE if the tile set has them. The game needs the two to have the ids 125
    and 126, and leaves id 127 blank (its flood fill marks a group by writing that byte over it for a moment)."""
    by_name = {t["name"]: t for t in tiles}
    if not all(n in by_name for n in TELEPORT_NAMES):
        return None
    got = tuple(by_name[n]["byte"] for n in TELEPORT_NAMES)
    if got != (125, 126):
        raise AssetError(f"the teleport tiles must have the ids 125 and 126, got {got[0]} and {got[1]}")
    if any(t["id"] == 127 for t in tiles):
        raise AssetError("tile id 127 must stay free: the teleport code marks tiles with it")
    return got


def teleport_groups(kinds: dict[tuple[int, int], int]) -> list[dict]:
    """The teleporters of a level. ``kinds`` maps (column, row) to the kind of every teleport tile (0 = TELEPORT, 1 =
    TELEPORT_ONCE). Teleport tiles that touch (left, right, above, below) are ONE teleporter, whatever their kinds. Returns
    them in reading order of their first tile (top row first, then leftmost): {"tiles": [(col, row), ...] in reading
    order, "head": the first of them, "kinds": the set of kinds in it}. The game goes from a teleporter to the next in
    this order (the last to the first) and arrives on the head tile."""
    seen: set[tuple[int, int]] = set()
    groups = []
    for r, c in sorted((r, c) for c, r in kinds):
        if (c, r) in seen:
            continue
        todo, tiles = [(c, r)], []
        seen.add((c, r))
        while todo:
            x, y = todo.pop()
            tiles.append((x, y))
            for n in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if n in kinds and n not in seen:
                    seen.add(n)
                    todo.append(n)
        tiles.sort(key=lambda t: (t[1], t[0]))
        groups.append({"tiles": tiles, "head": tiles[0], "kinds": {kinds[t] for t in tiles}})
    groups.sort(key=lambda g: (g["head"][1], g["head"][0]))
    return groups


def teleport_problems(kinds: dict[tuple[int, int], int], blocked) -> list[str]:
    """What is wrong with the teleporters of a level (none, if it has none): a group that mixes the two kinds, a group too
    big for the game's flood fill, no room to stand on the group's first tile (``blocked(col, row)`` is true for a tile
    he cannot stand in: solid or spikes), and a level with teleport tiles but fewer than two groups."""
    groups = teleport_groups(kinds)
    out = []
    for g in groups:
        c, r = g["head"]
        if len(g["kinds"]) > 1:
            out.append(f"the teleporter whose first tile is at column {c}, row {r} mixes the two kinds of teleport tile (all the tiles that touch must be of one kind)")
        if len(g["tiles"]) > MAX_TELEPORT_GROUP:
            out.append(f"the teleporter at column {c}, row {r} is {len(g['tiles'])} tiles (at most {MAX_TELEPORT_GROUP} that touch)")
        if r < 3 or blocked(c, r - 1) or blocked(c, r - 2):
            out.append(f"no room to stand on the teleporter at column {c}, row {r} (its first tile, where you arrive, needs two free tiles above it)")
    if groups and len(groups) < 2:
        c, r = groups[0]["head"]
        out.append(f"the teleporter at column {c}, row {r} is the only one: a level with teleport tiles needs at least two separate teleporters to go between")
    return out


# Teleporting dissolves him in 16 steps and rebuilds him in 16: the sprite is ANDed with an ordered-dither mask. Step s (0 = whole,
# 16 = gone) shows the pixel at (x, y) if the 4x4 Bayer matrix entry at (y mod 4, x mod 4) is at least s, so every step
# takes one more pixel out of each 4x4 block. A mask byte is the row's 4 columns twice over (a nibble n gives n * 17); the
# missiles (his third colour) take the byte rotated left by two bits, because of the way their bits are laid out.
BAYER4 = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]
DISSOLVE_STEPS = 16


def dissolve_masks() -> list[int]:
    """(DISSOLVE_STEPS + 1) steps of 4 mask bytes (one per row mod 4), step-major: index 4 * step + row % 4."""
    out = []
    for step in range(DISSOLVE_STEPS + 1):
        for row in range(4):
            nib = sum(8 >> k for k in range(4) if BAYER4[row][k] >= step)
            out.append(nib * 17)
    return out


def render_dissolve() -> str:
    return "; Generated by tools/build_assets.py - do not edit.\ntp_mask:\n" + _bytes_block(dissolve_masks(), 4) + "\n"


DOOR_W, DOOR_H = 2, 3
# the exit door's six tiles as (column, rows up) from the bottom left one, in the order of DOOR_NAMES
DOOR_CELLS = [(0, 0), (1, 0), (0, 1), (1, 1), (0, 2), (1, 2)]
DOOR_NAMES = ["DOOR_BL", "DOOR_BR", "DOOR_ML", "DOOR_MR", "DOOR_TL", "DOOR_TR"]
FADE_STEPS = 16  # the door fades in and out in this many steps


def door_bytes(tiles: list[dict]) -> tuple[int, ...] | None:
    """The map bytes of the exit door's tiles (bottom left, bottom right, middle left, middle right, top left,
    top right) if the tile set has a door. The game draws them from the character set one step at a time, so their ids
    must be consecutive."""
    by_name = {t["name"]: t for t in tiles}
    if not all(n in by_name for n in DOOR_NAMES):
        return None
    ids = [by_name[n]["id"] for n in DOOR_NAMES]
    if ids != list(range(ids[0], ids[0] + len(ids))):
        raise AssetError(f"the door's tiles {', '.join(DOOR_NAMES)} need consecutive ids, got {ids}")
    return tuple(by_name[n]["byte"] for n in DOOR_NAMES)


def fade_thresholds() -> list[int]:
    """For each of the door's 192 pixels (index = 4 * the byte's place in the door's tiles + the pixel's place in the
    byte) the fade step, 0-15, from which it shows. Every run of 16 pixels has each step once, so the door appears
    evenly, in an order that looks random. (A fixed generator, so the game and the editor agree.)"""
    state = 1980
    out: list[int] = []
    for _ in range(len(DOOR_NAMES) * 8 * 4 // 16):
        perm = list(range(FADE_STEPS))
        for i in range(FADE_STEPS - 1, 0, -1):
            state = (state * 75 + 74) % 65537
            j = state % (i + 1)
            perm[i], perm[j] = perm[j], perm[i]
        out += perm
    return out


def pack_nibbles(values: list[int]) -> list[int]:
    """Two 0-15 values per byte, the even index in the low nibble."""
    return [(values[i] & 0xF) | ((values[i + 1] & 0xF) << 4) for i in range(0, len(values), 2)]


def render_fade() -> str:
    return (
        "; Generated by tools/build_assets.py - do not edit.\n"
        "; door_thr: two fade steps per byte, even index in the low nibble.\n"
        "door_thr:\n" + _bytes_block(pack_nibbles(fade_thresholds())) + "\n"
    )


# -------------------------------------------------------------- palette


SPLASH_COLOURS = ("splash_bg", "splash_light", "splash_navy", "splash_white")  # pixel values 0-3 of the title picture
# the player's own colours and the title picture's: optional in the file
PALETTE_DEFAULTS = {"player": 0x4E, "eyes": 0x0E, "splash_bg": 0x4C, "splash_light": 0x4E, "splash_navy": 0x92, "splash_white": 0x0E}


def parse_palette(path: Path) -> dict:
    """assets/palette.txt: {'hues': [8 colour bytes], 'grey', 'white', 'ice', 'hud', 'background', 'player', 'eyes'}.
    ``player`` (Mr. Bubble's body, Player 0) and ``eyes`` (Player 3) default to $4E and $0E when missing. His third
    colour (the missiles) is the playfield's colour 3, i.e. ``ice``."""
    out: dict = {}
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        text = raw.split("#", 1)[0].strip()
        if not text:
            continue
        key, *vals = text.split()
        try:
            nums = [int(v, 16) for v in vals]
        except ValueError:
            raise AssetError(f"{path}:{n}: colours are hex bytes, got {vals!r}") from None
        if any(not 0 <= v <= 255 for v in nums):
            raise AssetError(f"{path}:{n}: colour bytes are 00-FF")
        if key == "hues":
            if len(nums) != 8:
                raise AssetError(f"{path}:{n}: 'hues' needs 8 colours (one per row of the cycle), got {len(nums)}")
            out[key] = nums
        elif key in ("grey", "white", "ice", "hud", "background", "player", "eyes") + SPLASH_COLOURS:
            if len(nums) != 1:
                raise AssetError(f"{path}:{n}: {key!r} takes one colour")
            out[key] = nums[0]
        else:
            raise AssetError(f"{path}:{n}: unknown palette entry {key!r}")
    for key, default in PALETTE_DEFAULTS.items():
        out.setdefault(key, default)
    missing = {"hues", "grey", "white", "ice", "hud", "background"} - out.keys()
    if missing:
        raise AssetError(f"{path}: missing palette entries: {', '.join(sorted(missing))}")
    return out


def render_palette(pal: dict) -> str:
    return (
        "; Generated by tools/build_assets.py - do not edit.\n"
        f"PAL_GREY  = ${pal['grey']:02X}\nPAL_WHITE = ${pal['white']:02X}\nPAL_ICE   = ${pal['ice']:02X}\n"
        f"PAL_HUD   = ${pal['hud']:02X}\nPAL_BG    = ${pal['background']:02X}\n"
        f"PAL_PLAYER = ${pal['player']:02X}          ; Mr. Bubble: body (Player 0)\n"
        f"PAL_EYES   = ${pal['eyes']:02X}          ; his eyes (Player 3)\n"
        "PAL_THIRD  = PAL_ICE          ; his third colour (the missiles) is the playfield's colour 3\n"
        f"PAL_SPLASH_BG    = ${pal['splash_bg']:02X}          ; the title picture: pixel value 0 (COLBK) ...\n"
        f"PAL_SPLASH_LIGHT = ${pal['splash_light']:02X}          ; ... 1 (COLPF0)\n"
        f"PAL_SPLASH_NAVY  = ${pal['splash_navy']:02X}          ; ... 2 (COLPF1), which is also the colour of the title's text\n"
        f"PAL_SPLASH_WHITE = ${pal['splash_white']:02X}          ; ... 3 (COLPF2)\n"
        "pal_hues:\n" + _bytes_block(pal["hues"], 8) + "\n"
    )


def natural_key(p: Path) -> list:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", p.stem)]


# -------------------------------------------------------------- screens


def parse_screen(path: Path, charmap: dict[str, int], tile_chars: dict[str, int]) -> list[int]:
    """A full 40x24 text screen. Font characters win over tile characters (so H is a letter, not a ladder)."""
    # Rows may start with '# ' (a brick followed by a space), so only '#!' lines are comments here.
    rows = [line.rstrip("\n") for line in path.read_text(encoding="utf-8").splitlines() if not line.startswith("#!")]
    if len(rows) > ROWS:
        raise AssetError(f"{path}: has {len(rows)} rows, at most {ROWS}")
    rows += [""] * (ROWS - len(rows))
    data = []
    for r, line in enumerate(rows):
        if len(line) > COLS:
            raise AssetError(f"{path}: row {r} is {len(line)} wide, at most {COLS}")
        for c, ch in enumerate(line.ljust(COLS)):
            if ch in charmap:
                data.append(charmap[ch])
            elif ch in tile_chars:
                data.append(tile_chars[ch])
            else:
                raise AssetError(f"{path}: unknown character {ch!r} at row {r}, column {c}")
    return data + [0] * (LEVEL_BYTES - len(data))


def render_screens(screens: list[tuple[str, list[int]]]) -> str:
    out = ["; Generated by tools/build_assets.py - do not edit."]
    for name, data in screens:
        out += [f"screen_{name}:", _bytes_block(data)]
    return "\n".join(out) + "\n"


# --------------------------------------------------------------- splash


def parse_splash(path: Path) -> list[list[int]]:
    """assets/splash.txt: SPLASH_H rows of SPLASH_W characters '0'-'3' (pixel values of ANTIC mode E). Lines that
    start with '#' and blank lines are comments."""
    rows = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    rows = [r for r in rows if r and not r.startswith("#")]
    if len(rows) != SPLASH_H:
        raise AssetError(f"{path}: has {len(rows)} pixel rows, needs exactly {SPLASH_H}")
    out = []
    for y, row in enumerate(rows):
        if len(row) != SPLASH_W:
            raise AssetError(f"{path}: row {y} is {len(row)} pixels wide, needs exactly {SPLASH_W}")
        for x, ch in enumerate(row):
            if ch not in "0123":
                raise AssetError(f"{path}: unknown pixel {ch!r} at row {y}, column {x} (only 0, 1, 2 and 3)")
        out.append([int(ch) for ch in row])
    return out


def pack_splash(bitmap: list[list[int]]) -> bytes:
    """ANTIC mode E bytes: four pixels each, the leftmost in bits 7-6, SPLASH_LINE bytes a line, with the lines from
    SPLASH_SPLIT on moved up to the next 4 KB boundary (zero padding between): the display list points its second
    load-memory-scan at it, because one mode line cannot straddle the boundary."""
    data = bytearray()
    for y, row in enumerate(bitmap):
        if y == SPLASH_SPLIT:
            data += bytes(4096 - len(data))
        for x in range(0, SPLASH_W, 4):
            a, b, c, d = row[x : x + 4]
            data.append(a << 6 | b << 4 | c << 2 | d)
    return bytes(data)


def pack_splash_delta(bitmap: list[list[int]]) -> list[int]:
    """The picture, one row at a time, compared with the row above it. Each row is five groups of eight bytes.
    A group is a flag byte (bit 0 is the leftmost byte; a set bit is a stored byte, a clear bit is a copy of the
    byte above) followed by just the stored bytes. The first row is all stored. The 16 bytes of padding that
    pack_splash inserts at the 4 KB boundary are not stored: the unpacker skips them."""
    rows: list[list[int]] = []
    for row in bitmap:
        packed = []
        for x in range(0, SPLASH_W, 4):
            a, b, c, d = row[x : x + 4]
            packed.append(a << 6 | b << 4 | c << 2 | d)
        rows.append(packed)
    out: list[int] = []
    prev: list[int] | None = None
    for row in rows:
        for group in range(SPLASH_LINE // 8):
            flag = 0
            literals: list[int] = []
            for i in range(8):
                value = row[group * 8 + i]
                if prev is None or value != prev[group * 8 + i]:
                    flag |= 1 << i
                    literals.append(value)
            out.append(flag)
            out.extend(literals)
        prev = row
    return out


def unpack_splash_delta(data: bytes | list[int]) -> bytes:
    """Inverse of pack_splash_delta: the bytes pack_splash would have produced, padding included."""
    raw = bytes(data)
    i = 0
    total = 4096 + (SPLASH_H - SPLASH_SPLIT) * SPLASH_LINE
    out = bytearray(total)
    prev_at: int | None = None
    dest = 0
    for line in range(SPLASH_H):
        if line == SPLASH_SPLIT:
            dest = 4096
        row_at = dest
        for _group in range(SPLASH_LINE // 8):
            flag = raw[i]
            i += 1
            for bit in range(8):
                if flag & (1 << bit):
                    value = raw[i]
                    i += 1
                elif prev_at is None:
                    value = 0
                else:
                    value = out[prev_at + (dest - row_at)]
                out[dest] = value
                dest += 1
        prev_at = row_at
    if i != len(raw):
        raise ValueError(f"splash delta used {i} of {len(raw)} bytes")
    return bytes(out)


def render_splash(bitmap: list[list[int]]) -> str:
    packed = pack_splash_delta(bitmap)
    return (
        "; Generated by tools/build_assets.py - do not edit.\n"
        f"SPLASH_LINES = {SPLASH_H}          ; mode E lines of the picture (22 text rows' worth)\n"
        f"SPLASH_SPLIT = {SPLASH_SPLIT}          ; the first block holds this many lines, the second starts on the next 4 KB boundary\n"
        f"; {len(packed)} bytes, unpacked over the picture RAM at startup (pack_splash_delta)\n"
        "splash_pack:\n"
        + _bytes_block(packed, 20)
        + "\n"
    )


# ----------------------------------------------------------------- main


def load_levels(assets: Path, tiles: list[dict]) -> list[dict]:
    """Every level in assets/levels, parsed, in the order they are played: by level number, lowest first."""
    chars = {t["char"]: t["byte"] for t in tiles if t["char"] is not None}
    solid_bytes = {t["byte"] for t in tiles if t["solid"]}
    paths = sorted((assets / "levels").glob("*.txt"), key=natural_key)
    if not paths:
        raise AssetError("no levels in assets/levels/")
    caps = cap_families(tiles)
    dots = dot_families(tiles)
    twins = twin_families(tiles)
    door = door_bytes(tiles)
    tele = teleport_bytes(tiles)
    levels = [parse_level(p, chars, solid_bytes, caps, dots=dots, door=door, twins=twins, teleport=tele) for p in paths]
    levels.sort(key=level_key)
    for a, b in zip(levels, levels[1:]):
        if a["number"] == b["number"]:
            raise AssetError(f"{a['name']} and {b['name']} are both level number {format_number(a['number'])}: the numbers say what order "
                             "the levels are played in, so each needs its own ('#! number:' in the file, or the Number field in the editor)")
    return levels


def cart_include(levels: list[dict], names: list[str] | None) -> tuple[str, list[str], str | None]:
    """The text of levels_cart.inc, the names of the levels in it and why it has none. The cartridge gets the levels that say
    ``#! cart: yes`` unless ``names`` picks others; every level of both sorts is in the game's order (by number). When the flagged levels
    cannot be had (none, or too many for the cartridge) the include is a ``.fatal`` that says so, so that only the cartridge build stops;
    levels named on the command line are asked for, so there that is an error."""
    try:
        chosen = select_levels(levels, names) if names else cart_levels(levels)
        if not chosen:
            raise AssetError("no level is marked for the cartridge: tick 'In cartridge' in the level editor, or put '#! cart: yes' in the level files")
        return render_levels_cart(chosen), [lv["name"] for lv in chosen], None
    except AssetError as exc:
        if names:
            raise
        return f'        .fatal "{str(exc).replace(chr(34), chr(39))}"\n', [], str(exc)


def build(root: Path, out: Path, cart_levels: list[str] | None = None) -> tuple[list[str], str | None]:
    """Write every generated include. The cartridge gets the levels marked for it (or ``cart_levels``, file names, instead); the .xex and
    the disk always carry all of them. Returns the names of the cartridge's levels, and why it has none if it has none."""
    assets = root / "assets"
    tiles = parse_tiles(assets / "tiles.txt")
    font = parse_font(assets / "font.txt") if (assets / "font.txt").exists() else []
    consts, charset = render_tiles(tiles, font)
    frames = parse_sprite_frames(assets / "sprites.txt")
    chars = {t["char"]: t["byte"] for t in tiles if t["char"] is not None}
    levels = load_levels(assets, tiles)
    cmap = font_charmap(font)
    screens = [(p.stem, parse_screen(p, cmap, chars)) for p in sorted((assets / "screens").glob("*.txt"))]
    out.mkdir(parents=True, exist_ok=True)
    (out / "tiles.inc").write_text(consts)
    (out / "charset.inc").write_text(charset)
    (out / "tileflags.inc").write_text(render_tile_flags(tiles))
    if (assets / "palette.txt").exists():
        (out / "palette.inc").write_text(render_palette(parse_palette(assets / "palette.txt")))
    (out / "fade.inc").write_text(render_fade())
    (out / "dissolve.inc").write_text(render_dissolve())
    (out / "helix.inc").write_text(render_helix(tiles))
    (out / "font.inc").write_text(render_font_include(font))
    (out / "sprites.inc").write_text(render_sprites(frames))
    (out / "levels.inc").write_text(render_levels(levels))
    cart_text, cart_names, cart_problem = cart_include(levels, cart_levels)
    (out / "levels_cart.inc").write_text(cart_text)
    (out / "screens.inc").write_text(render_screens(screens))
    if (assets / "splash.txt").exists():
        (out / "splash.inc").write_text(render_splash(parse_splash(assets / "splash.txt")))
    return cart_names, cart_problem


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".", help="project root (default: current directory)")
    ap.add_argument("--out", default="src/gen", help="output directory (default: src/gen)")
    ap.add_argument("--cart-levels", default="", metavar="NAMES",
                    help="comma separated level file names (level1,level4,...) for the cartridge instead of the levels marked '#! cart: yes' "
                         "(they are played in level number order whatever order they are named in)")
    args = ap.parse_args(argv)
    root = Path(args.root)
    try:
        cart_names, cart_problem = build(root, root / args.out if not Path(args.out).is_absolute() else Path(args.out),
                                         [n for n in args.cart_levels.split(",") if n.strip()] or None)
    except AssetError as exc:
        print(f"asset error: {exc}", file=sys.stderr)
        return 1
    print(f"assets built into {args.out}")
    print(f"cartridge levels: {', '.join(cart_names)}" if cart_names else f"cartridge: cannot be built: {cart_problem}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
