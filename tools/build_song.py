#!/usr/bin/env python3
"""Turn assets/music/Happy_Pokey_Stomper.sap into the two binaries the title plays.

The SAP is a Raster Music Tracker 4 module (Roland Voss / Triace, 2014) plus the
RMT player. Both were linked for addresses this game already uses, so this script
moves them:

  player  $0390 -> $9C00     (the title picture ends at $9B8F)
  module  $4000 -> $A400     (page aligned, so only the high bytes of its pointers move)
  its variables $0280 -> $B350  (the player clears them itself; they are not in the file)

The cartridge build (src/main.s with CART) keeps the module in a ROM bank at the same address, $A400, but the player
and its variables must be in RAM, and the cartridge hides everything from $A000 up: so there the player goes to $7800
(the 2 KB after the player/missile area) and the variables to $9C00. That is a second copy of the player,
stomper_player_cart.bin; the module is the same file.

The title is up for TITLE_SECS at most (the game then starts the attract run, and the song starts again from line 0 the next
time the title comes back), so only the song lines that can be heard in that time are kept: see trim_module. The rest of the
song and its tracks are not stored (the module shrinks from 3907 bytes to about 900).

Only instructions the player actually reaches are patched. The pitch and volume
tables that fill the rest of the player are left byte for byte.
"""

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SAP = ROOT / "assets/music/Happy_Pokey_Stomper.sap"
OUT = ROOT / "src/gen"

# Where the two blocks land, and how far each kind of address moves.
PLAYER_AT, MODULE_AT, VARS_AT = 0x9C00, 0xA400, 0xB350
CART_PLAYER_AT, CART_VARS_AT = 0x7800, 0x9C00
PLAYER_LO, PLAYER_HI = 0x0390, 0x0B60          # inclusive
MODULE_LO, MODULE_HI = 0x4000, 0x4F42
VARS_LO, VARS_HI = 0x0280, 0x0327
D_MODULE = MODULE_AT - MODULE_LO
D_PLAYER = PLAYER_AT - PLAYER_LO
D_VARS = VARS_AT - VARS_LO


def place(player_at: int, vars_at: int) -> None:
    """Choose where relocate_player puts the player and its variables."""
    global PLAYER_AT, VARS_AT, D_PLAYER, D_VARS
    PLAYER_AT, VARS_AT = player_at, vars_at
    D_PLAYER = PLAYER_AT - PLAYER_LO
    D_VARS = VARS_AT - VARS_LO

# Instruction length by opcode. $A2 (LDX immediate) is 2 bytes; treating it as 1
# shifts every later instruction and the addresses get patched in the wrong place.
LENGTH = bytes([
    2,2,1,2, 2,2,2,2, 1,2,1,2, 3,3,3,3,  2,2,1,2, 2,2,2,2, 1,3,1,3, 3,3,3,3,
    3,2,1,2, 2,2,2,2, 1,2,1,2, 3,3,3,3,  2,2,1,2, 2,2,2,2, 1,3,1,3, 3,3,3,3,
    1,2,1,2, 2,2,2,2, 1,2,1,2, 3,3,3,3,  2,2,1,2, 2,2,2,2, 1,3,1,3, 3,3,3,3,
    1,2,1,2, 2,2,2,2, 1,2,1,2, 3,3,3,3,  2,2,1,2, 2,2,2,2, 1,3,1,3, 3,3,3,3,
    2,2,1,2, 2,2,2,2, 1,2,1,2, 3,3,3,3,  2,2,1,2, 2,2,2,2, 1,3,1,3, 3,3,3,3,
    2,2,2,2, 2,2,2,2, 1,2,1,2, 3,3,3,3,  2,2,1,2, 2,2,2,2, 1,3,1,3, 3,3,3,3,
    2,2,1,2, 2,2,2,2, 1,2,1,2, 3,3,3,3,  2,2,1,2, 2,2,2,2, 1,3,1,3, 3,3,3,3,
    2,2,1,2, 2,2,2,2, 1,2,1,2, 3,3,3,3,  2,2,1,2, 2,2,2,2, 1,3,1,3, 3,3,3,3,
])
# Opcodes whose operand is a 16-bit address. Immediates ($A9 and friends) are not here:
# patching those would corrupt the player.
ABSOLUTE = {
    0x0D, 0x0E, 0x19, 0x1D, 0x1E, 0x20, 0x2C, 0x2D, 0x2E, 0x39, 0x3D, 0x3E,
    0x4C, 0x4D, 0x4E, 0x59, 0x5D, 0x5E, 0x6C, 0x6D, 0x6E, 0x79, 0x7D, 0x7E,
    0x8C, 0x8D, 0x8E, 0x99, 0x9D, 0xAC, 0xAD, 0xAE, 0xB9, 0xBC, 0xBD, 0xBE,
    0xCC, 0xCD, 0xCE, 0xD9, 0xDD, 0xDE, 0xEC, 0xED, 0xEE, 0xF9, 0xFD, 0xFE,
}
for op in ABSOLUTE:
    if LENGTH[op] != 3:
        raise SystemExit(f"opcode ${op:02X} is not a 3-byte instruction")
if LENGTH[0xA2] != 2:
    raise SystemExit("LDX immediate must be 2 bytes or the player is relocated out of step")


def blocks(data: bytes) -> dict[int, bytes]:
    """SAP blocks after the header: {load address: bytes}."""
    i = data.index(b"\xff\xff") + 2
    out = {}
    while i < len(data):
        start = data[i] | (data[i + 1] << 8)
        end = data[i + 2] | (data[i + 3] << 8)
        n = end - start + 1
        out[start] = data[i + 4:i + 4 + n]
        i += 4 + n
    return out


def relocate_player(player: bytearray) -> int:
    """Patch absolute addresses in the code the player actually runs. Returns how many."""
    seen = bytearray(len(player))
    starts: list[int] = []
    # The five entries the SAP header's stubs jump to: init, play, sfx, silence, sfx-off.
    queue = [0x0600, 0x0603, 0x0606, 0x0609, 0x060C]
    while queue:
        pc = queue.pop()
        while PLAYER_LO <= pc <= PLAYER_HI and not seen[pc - PLAYER_LO]:
            op = player[pc - PLAYER_LO]
            n = LENGTH[op]
            if n == 0:
                raise SystemExit(f"illegal opcode ${op:02X} at ${pc:04X}")
            starts.append(pc)
            for k in range(n):
                seen[pc - PLAYER_LO + k] = 1
            if op == 0x4C:                                  # jmp
                queue.append(player[pc - PLAYER_LO + 1] | (player[pc - PLAYER_LO + 2] << 8))
                break
            if op == 0x6C:
                raise SystemExit(f"indirect jump at ${pc:04X}, which this relocator does not follow")
            if op == 0x20:                                  # jsr, then fall through
                queue.append(player[pc - PLAYER_LO + 1] | (player[pc - PLAYER_LO + 2] << 8))
            if op in (0x10, 0x30, 0x50, 0x70, 0x90, 0xB0, 0xD0, 0xF0):
                rel = player[pc - PLAYER_LO + 1]
                queue.append((pc + 2 + rel - (256 if rel & 128 else 0)) & 0xFFFF)
            if op in (0x40, 0x60):                          # rti, rts
                break
            pc += n
        # The command dispatch patches a branch at run time, so the JMPs it lands on are
        # never reached by a fixed address. Pick up any jmp or jsr that nothing has walked.
        if not queue:
            for off in range(0x0600 - PLAYER_LO, len(player) - 2):
                if seen[off] or player[off] not in (0x20, 0x4C):
                    continue
                w = player[off + 1] | (player[off + 2] << 8)
                if PLAYER_LO <= w <= PLAYER_HI:
                    queue.append(PLAYER_LO + off)
                    break
    patched = 0
    for pc in starts:
        op = player[pc - PLAYER_LO]
        if op not in ABSOLUTE:
            continue
        at = pc - PLAYER_LO + 1
        w = player[at] | (player[at + 1] << 8)
        if PLAYER_LO <= w <= PLAYER_HI:
            w += D_PLAYER
        elif 0x027F <= w <= VARS_HI:                        # $027F is the base of the clearing loop
            w += D_VARS
        else:
            continue
        player[at] = w & 0xFF
        player[at + 1] = w >> 8
        patched += 1
    # Pitch tables live in the player and are not reached by a full address. The high
    # byte is the immediate of `lda #$04 / sta $D6`, and the low bytes are the even
    # entries of the 16-byte table at the start of the player (the odd entries are
    # distortion values, and must stay). The player did not move by a whole number of
    # pages, so both halves change.
    page_load = 0x0821 - PLAYER_LO
    if player[page_load:page_load + 3] != bytes([0xA9, 0x04, 0x85]):
        raise SystemExit("the pitch-table page load is not where this song's player keeps it")
    player[page_load + 1] = 0x04 + (D_PLAYER >> 8)
    shift = D_PLAYER & 0xFF
    for i in range(0, 16, 2):
        if player[i] + shift > 0xFF:
            raise SystemExit("a pitch table crossed into the next page")
        player[i] += shift
    return patched


def relocate_module(module: bytearray) -> None:
    def move(off: int) -> None:
        w = module[off] | (module[off + 1] << 8)
        if MODULE_LO <= w <= MODULE_HI:
            w += D_MODULE
            module[off] = w & 0xFF
            module[off + 1] = w >> 8

    for off in range(0x08, 0x32, 2):        # the four header pointers, then the instrument pointers
        move(off)
    for i in range(0x37):                   # track high bytes, and only where the pair is a real track
        lo = module[(0x4032 - MODULE_LO) + i]
        hi = module[(0x4069 - MODULE_LO) + i]
        if MODULE_LO <= (lo | (hi << 8)) <= MODULE_HI:
            module[(0x4069 - MODULE_LO) + i] = hi + (D_MODULE >> 8)
    # A $FE inside a track is a command, not an address. The one jump in the song
    # itself sits two bytes after the $FE (FE, padding, then the word).
    move(0x4F41 - MODULE_LO)


TITLE_SECS = 10                 # TITLE_IDLE_SECS in src/main.s: how long the title (and so the song) lasts
SLOWEST_FPS = 60                # NTSC runs the most frames in those seconds
MODULE_TRACKS_AT = 0x32         # the module's track pointer tables, low bytes then high bytes (after the 17 instrument pointers)
HEADER_SONG = 0x0E


def song_frames(module: bytes) -> int:
    """Frames one song line lasts: tracks are `module[4]` rows long and a row is `module[5]` frames (the song speed). This song
    never changes its speed (checked once by playing the full and the trimmed module side by side in the emulator for 700
    frames: the player's output was identical; see tests/test_song.py for what is checked on every run)."""
    return module[4] * module[5] // module[6]


def trim_module(module: bytes, seconds: int = TITLE_SECS, fps: int = SLOWEST_FPS) -> bytes:
    """The part of a relocated module (at MODULE_AT) that plays in the first ``seconds``: its first song lines, then a jump
    back to the start (never reached in time), the tracks those lines use, and every instrument (they are small).

    Layout of the result: header, instrument pointers, track pointers (only as many as the highest track used), the
    instruments, the tracks, the song. Nothing in an instrument or a track holds an address, so they move freely; only the
    header, the pointer tables and the song's jump are rewritten."""
    base = MODULE_AT
    word = lambda off: module[off] | (module[off + 1] << 8)
    inst_ptrs = [word(o) for o in range(0x10, MODULE_TRACKS_AT, 2)]
    n_old = (word(0x0C) - word(0x0A))                    # tracks in the old table
    tracks = [module[word(0x0A) - base + i] | (module[word(0x0C) - base + i] << 8) for i in range(n_old)]
    song_at = word(HEADER_SONG) - base
    lines = [module[i:i + 4] for i in range(song_at, len(module) - 4, 4)]
    n_lines = -(-seconds * fps // song_frames(module))      # round up: a line is kept if any of it is heard
    if n_lines >= len(lines):
        raise SystemExit(f"the song has {len(lines)} lines and the title needs {n_lines}: nothing to trim")
    kept = [bytes(line) for line in lines[:n_lines]]
    used = sorted({t for line in kept for t in line if t != 0xFF})
    if any(t >= n_old or not tracks[t] for t in used):
        raise SystemExit("a song line in the first seconds uses a track that does not exist")
    n_tracks = used[-1] + 1
    # where each track ends: at the next thing in the module (the next track, or the song)
    starts = sorted({t for t in tracks if t} | {base + song_at})
    def track_bytes(t: int) -> bytes:
        a = tracks[t] - base
        b = starts[starts.index(tracks[t]) + 1] - base
        return bytes(module[a:b])
    inst_lo = min(p for p in inst_ptrs if p)
    inst_end = min(t for t in tracks if t)
    inst_data = bytes(module[inst_lo - base:inst_end - base])

    out = bytearray(module[:0x10])
    lo_at = MODULE_TRACKS_AT
    hi_at = lo_at + n_tracks
    inst_new = hi_at + n_tracks
    for p in inst_ptrs:
        out += bytes([0, 0]) if not p else ((p - inst_lo + base + inst_new).to_bytes(2, "little"))
    out += bytes(2 * n_tracks)                           # the track tables, filled in below
    out += inst_data
    track_new = {}
    for t in used:
        track_new[t] = base + len(out)
        out += track_bytes(t)
    song_new = base + len(out)
    for line in kept:
        out += line
    out += bytes([0xFE, 0x00]) + song_new.to_bytes(2, "little")      # go back to the first line
    for t, a in track_new.items():
        out[lo_at + t] = a & 0xFF
        out[hi_at + t] = a >> 8
    for off, v in ((0x0A, base + lo_at), (0x0C, base + hi_at), (HEADER_SONG, song_new)):
        out[off:off + 2] = v.to_bytes(2, "little")
    return bytes(out)


def full_module() -> bytes:
    """The whole song, relocated to MODULE_AT."""
    module = bytearray(blocks(SAP.read_bytes())[MODULE_LO])
    if module[:4] != b"RMT4":
        raise SystemExit("not an RMT4 module")
    relocate_module(module)
    return bytes(module)


def main() -> None:
    parts = blocks(SAP.read_bytes())
    full = full_module()
    module = bytearray(trim_module(full))
    OUT.mkdir(exist_ok=True)
    (OUT / "stomper_module_full.bin").write_bytes(full)      # the whole song (not built into the game; tests/test_song.py compares)
    (OUT / "stomper_module.bin").write_bytes(module)
    for name, (at, vars_at) in (("stomper_player.bin", (0x9C00, 0xB350)), ("stomper_player_cart.bin", (CART_PLAYER_AT, CART_VARS_AT))):
        place(at, vars_at)
        player = bytearray(parts[PLAYER_LO])
        n = relocate_player(player)
        if player[0x0270] != 0x4C or (player[0x0271] | (player[0x0272] << 8)) != PLAYER_AT + 0x027F:
            raise SystemExit("the init entry did not land where the game calls it")
        (OUT / name).write_bytes(player)
        print(f"player {len(player)} bytes at ${PLAYER_AT:04X}, variables at ${VARS_AT:04X}, {n} addresses moved ({name})")
    print(f"module {len(module)} bytes at ${MODULE_AT:04X}")


if __name__ == "__main__":
    main()
