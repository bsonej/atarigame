#!/usr/bin/env python3
"""Pack the linker's output into an Atari 8-bit cartridge image (128 KB, Atarimax / MaxFlash type).

    mkcart.py --dir build/cart -o build/atarigame.car

The cartridge window is 8 KB at $A000-$BFFF. Writing to $D500+n shows bank n there (n = 0-15 here; the same scheme
reaches 128 banks, 1 MB, on the 1 MB cartridges). The 16 banks:

    0       boot: the header at $BFFA and the stub that copies the game into RAM (tools/cartboot.s)
    1       home: the character set ($A000, copied to $6000), the title song's module ($A400), the packed title picture
            ($B600). Always showing except while a level is copied
    2-4     the program (code.bin, loaded at $2000) and the title song's player (songp.bin, loaded at $7800), copied to RAM
    5-14    the levels, one level never split between banks (build_assets.render_levels_cart)
    15      a second copy of the boot bank, for cartridges that start at the last bank

The game itself runs from RAM exactly as the .xex does, so nothing else about it changes. The ``.car`` file is the
ROM behind a 16 byte header (the emulators' and flash cartridges' format); ``--rom`` writes the bare ROM too.
"""

from __future__ import annotations

import argparse
import re
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

BANK = 0x2000
BANKS = 16
BOOT_BANKS = (0, 15)
HOME = 1
COPY_BANKS = (2, 3, 4)
LEVEL_BANKS = range(5, 15)
WINDOW = 0xA000
CAR_TYPE_ATMAX_128 = 41             # the cartridge type number in a .car header (Atari800's list)
HOME_CHARSET, HOME_SONG, HOME_PACK = 0x0000, 0x0400, 0x1600   # offsets in the home bank


class CartError(Exception):
    pass


def read_label(path: Path, name: str) -> int:
    pat = re.compile(r"^al\s+([0-9A-Fa-f]+)\s+\.?" + re.escape(name) + r"\s*$")
    for line in path.read_text().splitlines():
        m = pat.match(line)
        if m:
            return int(m.group(1), 16)
    raise CartError(f"label {name!r} not found in {path}")


def plan(files: dict[str, bytes]) -> tuple[list[bytearray], list[tuple[int, int, int, int]]]:
    """The banks (without the boot bank) and the chunks the stub copies: (bank, address in the window, RAM address, length)."""
    banks = [bytearray([0xFF]) * BANK for _ in range(BANKS)]
    chunks: list[tuple[int, int, int, int]] = []

    def put(bank: int, offset: int, data: bytes, what: str) -> None:
        if offset + len(data) > BANK:
            raise CartError(f"{what} ({len(data)} bytes) does not fit bank {bank} at offset ${offset:04X}")
        banks[bank][offset:offset + len(data)] = data

    charset, song, pack = files["charset.bin"], files["song.bin"], files["splash.bin"]
    if len(charset) > HOME_SONG - HOME_CHARSET:
        raise CartError(f"the character set is {len(charset)} bytes: more than the 1 KB below the song")
    if HOME_SONG + len(song) > HOME_PACK:
        raise CartError(f"the song module ends at ${WINDOW + HOME_SONG + len(song):04X}, over the packed picture at ${WINDOW + HOME_PACK:04X}")
    put(HOME, HOME_CHARSET, charset, "the character set")
    put(HOME, HOME_SONG, song, "the song")
    put(HOME, HOME_PACK, pack, "the packed picture")
    chunks.append((HOME, WINDOW + HOME_CHARSET, 0x6000, len(charset)))

    # the program and the song's player are laid end to end over the copy banks, split where a bank ends
    bank_i, offset = 0, 0
    for name, ram in (("code.bin", 0x2000), ("songp.bin", 0x7800)):
        data = files[name]
        done = 0
        while done < len(data):
            if bank_i >= len(COPY_BANKS):
                raise CartError(f"the program does not fit the {len(COPY_BANKS)} banks reserved for it ({name})")
            n = min(len(data) - done, BANK - offset)
            put(COPY_BANKS[bank_i], offset, data[done:done + n], name)
            chunks.append((COPY_BANKS[bank_i], WINDOW + offset, ram + done, n))
            done += n
            offset += n
            if offset == BANK:
                bank_i, offset = bank_i + 1, 0
    for i, bank in enumerate(LEVEL_BANKS):
        data = files.get(f"lvb{i}.bin", b"")
        put(bank, 0, data, f"level bank {i}")
    return banks, chunks


def boot_bank(workdir: Path, run: int, chunks: list[tuple[int, int, int, int]]) -> bytes:
    """Assemble tools/cartboot.s with this build's chunk table: the 8 KB boot bank."""
    workdir = workdir.resolve()
    (workdir / "bootdata.inc").write_text(f"BOOT_RUN = ${run:04X}\nBOOT_HOME = {HOME}\n")
    (workdir / "bootchunks.inc").write_text(
        "".join(f"        .byte {b}\n        .word ${s:04X}, ${d:04X}, ${n:04X}\n" for b, s, d, n in chunks))
    for cmd in (
        ["ca65", "-I", str(workdir), "-o", str(workdir / "boot.o"), str(ROOT / "tools" / "cartboot.s")],
        ["ld65", "-C", str(ROOT / "cfg" / "cart-boot.cfg"), "-o", str(workdir / "boot.bin"), str(workdir / "boot.o")],
    ):
        r = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True)
        if r.returncode:
            raise CartError(f"{' '.join(cmd[:1])} failed:\n{r.stdout}{r.stderr}")
    boot = (workdir / "boot.bin").read_bytes()
    if len(boot) != BANK:
        raise CartError(f"the boot bank is {len(boot)} bytes, not {BANK}")
    return boot


def header(rom: bytes) -> bytes:
    """The .car header: 'CART', the type, the sum of every byte of the ROM (all big endian), and 4 unused bytes."""
    return b"CART" + struct.pack(">II", CAR_TYPE_ATMAX_128, sum(rom) & 0xFFFFFFFF) + bytes(4)


def build(workdir: Path, labels: Path) -> tuple[bytes, list[tuple[int, int, int, int]]]:
    files = {p.name: p.read_bytes() for p in workdir.glob("*.bin") if p.name != "boot.bin"}
    for need in ("code.bin", "charset.bin", "song.bin", "splash.bin", "songp.bin"):
        if need not in files:
            raise CartError(f"{workdir / need} is missing: run the linker with cfg/atari-cart.cfg first")
    banks, chunks = plan(files)
    boot = boot_bank(workdir, read_label(labels, "start"), chunks)
    for b in BOOT_BANKS:
        banks[b][:] = boot
    return b"".join(bytes(b) for b in banks), chunks


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", required=True, help="the directory the linker ran in (build/cart)")
    ap.add_argument("--labels", help="label file from ld65 -Ln (default: DIR/game.lbl)")
    ap.add_argument("-o", "--output", required=True, help="the .car file")
    ap.add_argument("--rom", help="also write the bare ROM here")
    args = ap.parse_args(argv)
    workdir = Path(args.dir)
    try:
        rom, chunks = build(workdir, Path(args.labels) if args.labels else workdir / "game.lbl")
    except (CartError, OSError) as exc:
        print(f"mkcart: {exc}", file=sys.stderr)
        return 1
    Path(args.output).write_bytes(header(rom) + rom)
    if args.rom:
        Path(args.rom).write_bytes(rom)
    used = sum(1 for i in range(BANKS) if any(b != 0xFF for b in rom[i * BANK:(i + 1) * BANK]))
    print(f"{args.output}: {len(rom) // 1024} KB, {used} of {BANKS} banks used, {len(chunks)} chunks copied to RAM at start")
    return 0


if __name__ == "__main__":
    sys.exit(main())
