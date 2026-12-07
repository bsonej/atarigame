#!/usr/bin/env python3
"""Pack a .xex into an Atari disk image (.atr) as AUTORUN.SYS, in DOS 2's file system.

    mkatr.py -o build/atarigame.atr build/disk/atarigame.xex                 # a disk of its own: boots without DOS
    mkatr.py -o build/atarigame.atr --base dos25.atr build/disk/atarigame.xex   # AUTORUN.SYS added to your DOS disk

Without --base the disk is a blank single density disk (90 KB, 720 sectors of 128 bytes) whose boot sectors are
tools/diskboot.s: a loader that reads AUTORUN.SYS the way DOS does, so nothing but the game is on it. With --base the disk is
a copy of a DOS 2.0 / 2.5 disk (its boot sectors, DOS.SYS and DUP.SYS stay), and the game is written to it as AUTORUN.SYS
(replacing one that is there): DOS loads it at boot. The same file works either way; DOS lives at $0700-$1CFF, so the game
must not load anything below $2000 (the disk build, cfg/atari-disk.cfg, does not).

DOS 2's file system: sector 360 is the VTOC (a bitmap of free sectors), 361-368 the directory (8 entries of 16 bytes).
A file's sectors hold 125 bytes of it, then the file number (6 bits) and the next sector (10 bits), then the byte count.
"""

from __future__ import annotations

import argparse
import re
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SECTOR = 128
DATA = 125                       # file bytes in a sector
SECTORS = 720                    # single density
VTOC = 360
DIR_FIRST, DIR_LAST = 361, 368
BOOT_FIRST, BOOT_LAST = 1, 3
USABLE = 719                     # the VTOC's bitmap covers sectors 0-719, so the last one of a 720 sector disk is never used
ENTRY = 16
IN_USE, DELETED, DOS2_FILE = 0x40, 0x80, 0x02
AUTORUN = "AUTORUN.SYS"
LOADER_AT, LOADER_END = 0x0700, 0x0980     # the boot loader and its sector buffer (tools/diskboot.s)
DOS_TOP = 0x2000                 # everything DOS 2.x keeps in RAM is below this
FIRST_OFFSET = 9                 # in the boot sectors: the word that holds AUTORUN.SYS's first sector


class DiskError(Exception):
    pass


def split_name(name: str) -> bytes:
    base, _, ext = name.upper().partition(".")
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,7}", base) or not re.fullmatch(r"[A-Z0-9_]{0,3}", ext):
        raise DiskError(f"{name!r} is not a DOS 2 file name (up to 8 letters or digits, a dot and up to 3 more)")
    return base.ljust(8).encode() + ext.ljust(3).encode()


class Disk:
    """A single density disk: ``sectors`` is the count (720, or 1040 for a DOS 2.5 enhanced density disk)."""

    def __init__(self, data: bytes | bytearray, sectors: int = SECTORS) -> None:
        if len(data) != sectors * SECTOR:
            raise DiskError(f"a {sectors} sector disk is {sectors * SECTOR} bytes, not {len(data)}")
        self.data = bytearray(data)
        self.sectors = sectors

    # ---- creating and reading images ------------------------------------------------------------
    @classmethod
    def blank(cls) -> Disk:
        disk = cls(bytes(SECTORS * SECTOR))
        vtoc = disk.sector(VTOC)
        vtoc[0] = 2
        free = [n for n in range(BOOT_LAST + 1, USABLE + 1) if n != VTOC and not DIR_FIRST <= n <= DIR_LAST]
        for n in free:
            disk.mark(n, True)
        vtoc[1:3] = struct.pack("<H", len(free))
        vtoc[3:5] = struct.pack("<H", len(free))
        return disk

    @classmethod
    def from_atr(cls, raw: bytes) -> Disk:
        if len(raw) < 16 or raw[:2] != b"\x96\x02":
            raise DiskError("not an .atr file (no $0296 header)")
        size = struct.unpack("<H", raw[4:6])[0]
        if size != SECTOR:
            raise DiskError(f"the base disk has {size} byte sectors: only single and enhanced density (128 bytes) are supported")
        data = raw[16:]
        if len(data) // SECTOR not in (SECTORS, 1040) or len(data) % SECTOR:
            raise DiskError(f"the base disk has {len(data) / SECTOR:g} sectors: only 720 (90 KB) and 1040 (130 KB) are supported")
        return cls(data, len(data) // SECTOR)

    def to_atr(self) -> bytes:
        paragraphs = len(self.data) // 16
        return b"\x96\x02" + struct.pack("<HHB", paragraphs & 0xFFFF, SECTOR, paragraphs >> 16) + bytes(9) + bytes(self.data)

    # ---- sectors and the free-sector bitmap -----------------------------------------------------
    def sector(self, n: int) -> memoryview:
        if not 1 <= n <= self.sectors:
            raise DiskError(f"sector {n} is not on the disk")
        return memoryview(self.data)[(n - 1) * SECTOR:n * SECTOR]

    def is_free(self, n: int) -> bool:
        return bool(self.sector(VTOC)[10 + n // 8] & (0x80 >> (n % 8)))

    def mark(self, n: int, free: bool) -> None:
        vtoc = self.sector(VTOC)
        bit = 0x80 >> (n % 8)
        vtoc[10 + n // 8] = (vtoc[10 + n // 8] | bit) if free else (vtoc[10 + n // 8] & ~bit & 0xFF)

    def free_count(self) -> int:
        return struct.unpack("<H", bytes(self.sector(VTOC)[3:5]))[0]

    def _count(self, delta: int) -> None:
        self.sector(VTOC)[3:5] = struct.pack("<H", self.free_count() + delta)

    def free_sectors(self) -> list[int]:
        return [n for n in range(BOOT_LAST + 1, USABLE + 1) if self.is_free(n)]

    # ---- the directory --------------------------------------------------------------------------
    def entries(self) -> list[tuple[int, int, int, int, str]]:
        """(index, flag, sector count, first sector, name) of every entry that is in use."""
        out = []
        for i in range(8 * (DIR_LAST - DIR_FIRST + 1)):
            raw = bytes(self.sector(DIR_FIRST + i // 8)[(i % 8) * ENTRY:(i % 8 + 1) * ENTRY])
            if raw[0] & IN_USE and not raw[0] & DELETED:
                count, first = struct.unpack("<HH", raw[1:5])
                base, ext = raw[5:13].decode("ascii", "replace").rstrip(), raw[13:16].decode("ascii", "replace").rstrip()
                out.append((i, raw[0], count, first, base + ("." + ext if ext else "")))
        return out

    def find(self, name: str) -> tuple[int, int, int, int, str] | None:
        want = split_name(name).decode()
        for e in self.entries():
            if split_name(e[4]).decode() == want:
                return e
        return None

    def _entry(self, i: int) -> memoryview:
        return self.sector(DIR_FIRST + i // 8)[(i % 8) * ENTRY:(i % 8 + 1) * ENTRY]

    def chain(self, first: int, count: int) -> list[int]:
        """The sectors of a file, following the links."""
        out, n = [], first
        while n:
            if n in out or len(out) > count or not 1 <= n <= self.sectors:
                raise DiskError(f"the sector chain starting at {first} is broken at sector {n}")
            out.append(n)
            sec = self.sector(n)
            n = (sec[DATA] & 3) << 8 | sec[DATA + 1]
        return out

    def read_file(self, name: str) -> bytes:
        e = self.find(name)
        if e is None:
            raise DiskError(f"no file {name!r} on the disk")
        return b"".join(bytes(self.sector(n)[:self.sector(n)[DATA + 2]]) for n in self.chain(e[3], e[2]))

    def delete(self, name: str) -> bool:
        e = self.find(name)
        if e is None:
            return False
        sectors = self.chain(e[3], e[2])
        for n in sectors:
            self.mark(n, True)
        self._count(len(sectors))
        self._entry(e[0])[0] = DELETED
        return True

    def add_file(self, name: str, data: bytes) -> tuple[int, int]:
        """Write a file (replacing one of the same name). Returns its first sector and its sector count."""
        if not data:
            raise DiskError("an empty file has no sectors")
        key = split_name(name)
        self.delete(name)
        slot = next((i for i in range(8 * (DIR_LAST - DIR_FIRST + 1)) if not self._entry(i)[0] & IN_USE or self._entry(i)[0] & DELETED), None)
        if slot is None:
            raise DiskError("the directory is full (64 files)")
        need = -(-len(data) // DATA)
        free = self.free_sectors()
        if need > len(free):
            raise DiskError(f"{name} needs {need} sectors and the disk has {len(free)} free")
        mine = free[:need]
        for k, n in enumerate(mine):
            part = data[k * DATA:(k + 1) * DATA]
            nxt = mine[k + 1] if k + 1 < need else 0
            sec = self.sector(n)
            sec[:SECTOR] = part.ljust(DATA, b"\0") + bytes([(slot << 2) | (nxt >> 8), nxt & 0xFF, len(part)])
            self.mark(n, False)
        self._count(-need)
        self._entry(slot)[:ENTRY] = bytes([IN_USE | DOS2_FILE]) + struct.pack("<HH", need, mine[0]) + key
        return mine[0], need


# ---- the boot sectors --------------------------------------------------------------------------------


def boot_sectors(workdir: Path, first_sector: int) -> bytes:
    """Assemble tools/diskboot.s: the boot sectors (a multiple of 128 bytes), with the file's first sector filled in."""
    workdir.mkdir(parents=True, exist_ok=True)
    for cmd in (
        ["ca65", "-o", str(workdir / "diskboot.o"), str(ROOT / "tools" / "diskboot.s")],
        ["ld65", "-C", str(ROOT / "cfg" / "disk-boot.cfg"), "-o", str(workdir / "diskboot.bin"), str(workdir / "diskboot.o")],
    ):
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            raise DiskError(f"{cmd[0]} failed:\n{r.stdout}{r.stderr}")
    code = bytearray((workdir / "diskboot.bin").read_bytes())
    sectors = -(-len(code) // SECTOR)
    if sectors > BOOT_LAST:
        raise DiskError(f"the boot loader is {len(code)} bytes: more than the {BOOT_LAST} boot sectors")
    code += bytes(sectors * SECTOR - len(code))
    code[1] = sectors
    code[FIRST_OFFSET:FIRST_OFFSET + 2] = struct.pack("<H", first_sector)
    return bytes(code)


def xex_segments(xex: bytes) -> list[tuple[int, int]]:
    """The (start, end) of every load segment of a binary load file."""
    out, i = [], 0
    if xex[:2] != b"\xff\xff":
        raise DiskError("not a binary load file (it does not start with $FFFF)")
    while i < len(xex):
        start, end = struct.unpack("<HH", xex[i:i + 4])
        if start == 0xFFFF:
            i += 2
            continue
        if end < start or i + 4 + end - start + 1 > len(xex):
            raise DiskError(f"the segment ${start:04X}-${end:04X} runs past the end of the file")
        out.append((start, end))
        i += 4 + end - start + 1
    return out


def check_xex(xex: bytes, dos: bool) -> None:
    """Refuse a program that would load over the code that loads it: DOS (below $2000) or tools/diskboot.s and its buffer."""
    for start, end in xex_segments(xex):
        if start in (0x02E0, 0x02E2) and end <= 0x02E3:
            continue                      # RUNAD, INITAD
        if dos and start < DOS_TOP:
            raise DiskError(f"the segment ${start:04X}-${end:04X} is in the area DOS uses (below ${DOS_TOP:04X}): build with cfg/atari-disk.cfg")
        if not dos and start < LOADER_END and end >= LOADER_AT:
            raise DiskError(f"the segment ${start:04X}-${end:04X} overlaps the boot loader (${LOADER_AT:04X}-${LOADER_END - 1:04X})")


def build(xex: bytes, base: bytes | None, workdir: Path, name: str = AUTORUN) -> tuple[Disk, int, int]:
    check_xex(xex, dos=base is not None)
    if base is None:
        disk = Disk.blank()
        first, count = disk.add_file(name, xex)
        boot = boot_sectors(workdir, first)
        disk.data[:len(boot)] = boot
    else:
        disk = Disk.from_atr(base)
        first, count = disk.add_file(name, xex)
        if disk.find("DOS.SYS") is None:
            print("mkatr: warning: there is no DOS.SYS on the base disk, so it will not boot", file=sys.stderr)
    return disk, first, count


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("xex", help="the program (a binary load file)")
    ap.add_argument("-o", "--output", required=True, help="the .atr file")
    ap.add_argument("--base", help="a DOS 2.0 / 2.5 disk to add the game to (default: a disk of its own, no DOS)")
    ap.add_argument("--name", default=AUTORUN, help=f"the file name on the disk (default: {AUTORUN})")
    ap.add_argument("--workdir", default=str(ROOT / "build" / "disk"), help="where the boot loader is assembled")
    args = ap.parse_args(argv)
    try:
        xex = Path(args.xex).read_bytes()
        base = Path(args.base).read_bytes() if args.base else None
        disk, first, count = build(xex, base, Path(args.workdir), args.name)
    except (DiskError, OSError) as exc:
        print(f"mkatr: {exc}", file=sys.stderr)
        return 1
    Path(args.output).write_bytes(disk.to_atr())
    how = f"on a copy of {args.base}" if args.base else "with its own boot loader"
    print(f"{args.output}: {disk.sectors * SECTOR // 1024} KB disk {how}; {args.name} is {len(xex)} bytes in {count} sectors from sector {first}; "
          f"{disk.free_count()} sectors free")
    return 0


if __name__ == "__main__":
    sys.exit(main())
