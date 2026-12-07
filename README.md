# atarigame

A single-screen platformer / puzzle game for the **Atari 8-bit (XL/XE, 64 KB)** in 6502 assembly, in the spirit of
*Miner 2049er* and *Mr. Robot and His Robot Factory*. The title screen is a picture of Mr. Bubble (see
"The title screen" below); the game's own name is still undecided.

## Game flow

```
TITLE --fire--> new game --> come to life --> PLAY --> eat every dot, take every item, door opens, walk in
                                                      --> level clear --> next level (come to life) ...
  |                              ^              |
  | idle 10 s                    |              +--> death animation --> come to life (a life fewer)
  v                              |                                    \--> last life: GAME OVER --> TITLE
ATTRACT: an AI plays for 30 s, then back to TITLE; fire starts a real game
```

- **Title screen**: the Mr. Bubble splash picture, the hi-score and a blinking PRESS FIRE TO START (see "The title screen").
- **Attract mode**: after 10 s idle on the title an AI plays one level for 30 s (each run uses the next map), with a
  blinking DEMO marker where the lives are. Fire starts a real game. The 30 s are counted in frames and adapt to PAL
  (50 Hz) or NTSC (60 Hz).
- **The goal**: walk along every platform and eat its **dots** (1 point each), take every **item** (10 points) and,
  when nothing is left, the **exit door** appears (a flash and a rising tone): a blue police box, 2 tiles wide and 3
  tall, that fades in pixel by pixel. Walk into it to clear the level (100 points); it fades out the same way as you
  go through. Until it has appeared it is not there, so a level is not won by running to the end.
- **Lives** (3), **score** (kept when you die), **hi-score**, and the **level counter** are on the top row:
  `SCORE 00000 LEVEL 01  LIVES 3  LEFT 074` (LEFT = dots and items still to collect, up to 250 a level).
- **Colour**: every screen row has its own hue (a display-list interrupt rewrites the four colour registers at the
  start of each row), so a level is banded in the way of the arcade games it imitates. The hues step round eight
  colours, and move one step per level, so each level looks different. The grey, white, ice blue and the score row's
  colour are the same on every row. All of it comes from `assets/palette.txt`, which the editor reads too.
- **The player is Mr. Bubble**: a round pink bubble with eyes and a grin, 8x16 and drawn centred on the 4-wide physics
  box (so he overhangs a tile by about 2 pixels each side; only the 4 pixels in the middle collide). His eyes look the
  way he last moved (at you until he first moves), he leans while he walks, squashes to take off and on landing (4 frames),
  stretches while he rises, and pops on death. 13 frames in all. He is a bubble, so he **floats**: the picture is drawn
  `PLAYER_FLOAT` (2) scan lines above the surface he stands on. That is purely visual: the physics box, the collisions and
  the feet-only hazard rules are unchanged (`py` is still the top of a 16 line box whose bottom touches the floor). The
  value lives in `src/main.s`, `web/spritemodel.js`, `tools/render_level.py` and `tools/headless.py`, and a test checks they agree.
  On top of the hover he **bobs** like a bubble: `draw_player` looks the float up in `bob_float` (64 bytes: 2 + round(sin),
  so 1, 2 or 3 lines above the surface, never below it and never more than 3 above, a period of 64 frames) indexed by the
  OS frame counter `RTCLOK+2` (no new state in the game; the lookup is stored in the zero-page `pfloat` for the tests). All
  layers (body, eyes, the four missiles) use the same value and the same hide/wrap rule (`py - pfloat` of 200 or more hides
  him). It is purely visual: no physics, collision or hazard change, and it is not part of the state `test_engine.py`
  compares. `web/spritemodel.js` has the same table (`BOB_FLOAT`; a test checks it equals `main.s`), used by the editor's
  test play and the sprite editor's animation preview; `tools/render_level.py` keeps the mean hover (`PLAYER_FLOAT`).
  If `py` is so far above the screen that the image would start above PM byte 0 (the death hop), he is hidden rather than wrapped.
- **He has three colours**, all set in `assets/palette.txt`: `player` (body, Player 0, pink `$4E`), `eyes` (Player 3, white
  `$0E`) and a third (pupils and grin, `o` in `sprites.txt`) that is **the `ice` entry**. The third layer is drawn with the
  four **missiles** used as a fifth 8-clock-wide sprite (`GPRIOR` = `$11`: PRIOR bit 4, `SDMCTL` = `$3E` for missile DMA,
  `HPOSM0..3` = HPOS, +2, +4, +6, `SIZEM` = 0, so each missile is 2 clocks wide; the data is in the missile page `PMAREA+$300`,
  2 bits per missile per line: M0 bits 1-0 ... M3 bits 7-6, copied and erased with the other layers, with the same
  `PLAYER_FLOAT` and the same hide/wrap rule). Hardware makes a fifth player take the colour of playfield colour 3
  (`COLPF3`), which is the ice colour (the ice tiles and the exit door's blue), hence the coupling: changing `ice` changes
  his pupils too. Its priority is that of playfield colour 3, so it sits **behind the body and the eyes** (it shows through
  their holes, which is what the pupils and the grin are) and in front of the background, but behind playfield colours 0-2
  (so over a platform or a ladder pixel his pupils are hidden). Each `o` pixel is free (a missile is a 2-bit-wide player, one pixel per bit); a pixel is one character, so there is no pixel that is body and third at once.
- **Death animation**: red flash, the player hops, tumbles off the bottom of the screen, a falling tone. Falling past the bottom of the screen is death too: below the playfield there is nothing to land on.
- **Come to life animation**: at every start and respawn the player is drawn line by line from the top, then blinks, in
  cycling colours with a rising tone. You cannot move until it ends.
- **Game over screen** with the score, the hi-score and NEW HIGH SCORE!; fire (after one second) or 10 s returns to the title.
- Three levels; after the last one the maps repeat while the level counter keeps counting (to 99).

Dying restores the level (all items and dots back, the door shut) but keeps your score, as in the arcade games.

### Level design notes

- **Capsule platforms.** Every platform has a rounded end cap on each free end, so a platform reads as a free-standing
  object (see "End caps"). Platforms that run into a wall have no cap there. The side walls are the `W` tile: plain
  solid blocks with no caps and no dots, so a platform can run into them cleanly.
- **Dots** are not placed by hand. The asset tool puts one in every second middle tile of each run of a brick or thin
  platform (never on an end cap), but only where the player can stand to eat it: no solid tile in the two cells above and
  no spikes (a dot under a spike would be a trap). A dot is eaten by walking over it on the ground; jumping over one
  leaves it.
- **The door** is the `D` character: the bottom left tile of a 2x3 box. The compiler adds the other five tiles, so the
  two columns to its right and the two rows above must be empty. Every level needs exactly one. It is never solid. Its
  art is six `alt` tiles (ids 117-122 in `assets/tiles.txt`); the fade rewrites their six glyphs in the character set
  each frame from a 16-step table (`src/gen/fade.inc`, built by `tools/build_assets.py`, also sent to the editor).

## The title screen

The title is a picture of Mr. Bubble with two text rows under it. It has its own display list, `dlist_title` (next to the
game's `dlist` at `$6400`):

```
24 blank lines                       the same top as the game's display list
168 lines of ANTIC mode E            the picture: 160 x 168, 4 colours, 40 bytes a line
  LMS $8000  lines 0-101             one load-memory-scan per 4 KB block: ANTIC's address counter cannot cross a 4 KB
  LMS $9000  lines 102-167           boundary inside a line (102 lines are 4080 bytes; the packer pads up to $9000)
  DLI on line 167                    sets the text rows' colours
2 rows of mode 4 text                rows 22 (PRESS FIRE TO START, blinking) and 23 (HI-SCORE) of the screen RAM at $6500
8 lines of ANTIC mode E              the last 8 lines of the bitmap (168-175, LMS $9A50): the credit line
```

The bitmap file has 176 lines, but the last 8 are not part of the picture: the display list shows them below the text rows, and
they hold the credit, "BRIAN JONES 2026, HOMAGE TO RON ROSEN 1982", drawn as pixels in the font's 3x5 letters and the
picture's navy (the text is too long for the 40 columns of a text row, and the font has no B or J: those tile ids are the blade
hazard's). `python3 tools/credit.py` rewrites those 8 lines of `assets/splash.txt` from `CREDIT` in that file (safe to run again);
`tools/make_splash.py` does the same after converting the picture. `CREDIT_LINES` in `src/main.s` and `tools/credit.py` must agree.

- **Pixels and colours.** Mode E pixel values 0-3 are the background `COLBK` and `COLPF0-2`; they come from the shadow
  registers `COLOR4` and `COLOR0-2`, set from four entries of `assets/palette.txt`: `splash_bg` (pink, also the border
  and the text rows' background), `splash_light` (face, nose, "EST. 1961"), `splash_navy` (lettering, pupils, grin) and
  `splash_white` (eyes, bubble outlines). The text rows use navy letters: the interrupt on the picture's last line
  (`dli_title`) copies row 22 of the `pal0-3` tables into `COLPF0-3` for them (the title is not banded: every row of the
  tables holds the same colours). Edit the entries to retint the picture; the lowest bit of a luminance is not used.
- **Rows 0-21 of the screen RAM are not shown on the title** (the picture replaces them), so `assets/screens/title.txt` only
  has the HI-SCORE label in row 23; the game writes PRESS FIRE TO START in row 22 and the digits in row 23, column 22.
  The game-over screen has the normal display list, with the playfield's rainbow (`game_colors`: a hue a row, starting where the
  level just played would) and is drawn by `draw_gameover`: platform tiles scattered round the edge like pixels, nearly solid
  at the screen's edge and thinning out five tiles in (the odds are `go_dust` in `src/main.s`; the scatter is different every time,
  from POKEY's random register), the middle left open for the labels, and a BOOM either side of the heading: bubbles do not die,
  they pop. The heading is red (`pal3` of its row); `assets/screens/gameover.txt` is only a sketch of the labels.
- **Switching display lists** is done at the vertical blank, so it cannot tear: a mode change writes `SDLSTL` (the OS
  copies it at the next blank, together with the colour shadows), and a deferred vertical-blank routine (`vbi_hook`,
  installed with `SETVBV`) picks the display-list interrupt routine (`dli_title` or `dli`) that matches the display list the
  OS has just made current and resets the game's row counter, all inside the blank where no interrupt can happen.
  Going to the title first sets the picture's colours and the display list, waits one frame (`vwait`) and only then fills in
  the screen RAM and the pal tables, so the picture never shows the game's colours. Going from the title into a game
  fills everything first and switches at the next blank (the text rows may show a frame of the game's last two rows).
  Players and missiles are hidden on the title.
- **The song** (Happy Pokey Stomper, an RMT module) plays only while the title is up, 10 seconds, and starts again from its
  first line every time the title comes back. `tools/build_song.py` therefore stores only the song lines that can be heard in that
  time (2 of the 19: a line is 64 rows of 6 frames, 6.4 seconds at 60 Hz), the 4 tracks they use, and a jump back to the start; the module
  is about 800 bytes instead of 3907. If the title's idle time (`TITLE_IDLE_SECS`) is made longer, change `TITLE_SECS` in `tools/build_song.py`
  too (it fails if the song has fewer lines than needed). The room it left above the song holds `LEVELS_HI`.
- **Colours of the background** are held by `update_fx` each frame (`COLOR4`): the picture's pink on the title, black elsewhere.

### The picture and how it was made

`assets/splash-source.webp` (700 x 538, the Mr. Bubble ad) was converted by `tools/make_splash.py` into
`assets/splash.txt`. The picture really has four flat colours (background pink, light pink face/nose/lettering,
navy, and white for the eyes and bubble outlines), so there is no dithering: everything is a solid fill or a one or two pixel line.

1. A window of the source is cut out so that it keeps its proportions on the TV: a mode E pixel is about 1.5 times as wide as a
   line is tall (`PIXEL_ASPECT`), so 160 x 176 pixels correspond to a 700 x 513 window of the source (6 rows cut from
   the top, 19 from the bottom; `--top`, `--pixel-aspect`).
2. Every source pixel gets the nearest of four reference colours (CIE Lab distance): background, light, white, navy.
3. The print's grain is removed as small connected patches (fewer than 40 pixels) of the wrong class; the pale shapes
   (light pink and white together) are cleaned first so that the broken outlines of the bubbles stay in one piece.
4. Small pale shapes (the lettering "EST. 1961" and the little bubbles) are made one source pixel wider on each side so that their
   thin strokes survive; then the shapes are shrunk onto 160 x 176 by counting what share of each target pixel is covered by each class,
   with a bonus for the pale lines; a pale pixel is white if most of the pale pixels in it are white, else light pink.
5. A last pass on the bitmap removes isolated pixels (patches of fewer than 3).

Regenerate with `python3 tools/make_splash.py assets/splash-source.webp --preview /tmp/splash.png --compare /tmp/side.png`
(`pip install pillow` first; it overwrites `assets/splash.txt`, so keep hand edits elsewhere). Draw a preview of any
`splash.txt` with `python3 tools/make_splash.py --show assets/splash.txt /tmp/splash.png` (the colours are atari800's NTSC palette,
from `tools/atari_palette.py`, 3 x 2 upscale = the pixel shape on a TV). Dropped in the conversion: the (R) mark, the period after EST, and the finest grain.
`tools/build_assets.py` checks `splash.txt` (176 rows of 160 characters `0`-`3`, the last 8 being the credit) and packs it, four pixels to a byte (leftmost in the top bits).

## Play it in the browser

The level editor and the sprite editor are published at <https://bsonej.github.io/atarigame/>. That copy can be looked at and play-tested. Saving, the reachability checks and "Run in emulator" need the local server (`task editor`).

## Tools

```sh
brew install cc65 atari800 go-task    # ca65/ld65, the emulator, the task runner
```

## Build and run

```sh
task run          # build build/atarigame.xex and start it in atari800
task build        # just build
task run-map -- 4   # run with games starting on map 4 (to try the factory parts without clearing 1-3)
task check-levels # are all items on every map reachable? (a quick static check, see below)
task editor       # the drag-and-drop level editor in your browser (see "Level editor" below); its Sprite editor page edits Mr. Bubble
task test         # asset-tool tests + headless game tests (about 12 minutes)
task build-cart   # build build/atarigame.car (and .rom), the 128 KB cartridge (see "The cartridge")
task run-cart     # build it and start it in atari800
task build-cart LEVELS=level1,level4   # a cartridge with just those levels (they are still played by level number)
task build-disk   # build build/atarigame.atr, a 90 KB disk with every level (see "The disk")
task run-disk     # build it and boot it in atari800
task --list
```

Controls (set in `~/.atari800.cfg`, `SDL2_JOY_0_*`, for a laptop without a keypad): arrow keys move, Up/Down climb
ladders, Space jumps and starts the game. atari800's stock mapping was keypad 8/5/4/6 and right Ctrl.
In the emulator: F5 warm reset, F9 quit.

## The cartridge

`task build-cart` makes `build/atarigame.car`, a 128 KB **Atarimax / MaxFlash** cartridge (`.car` type 41; `build/atarigame.rom` is
the same ROM without the 16 byte header, for flashing). The `.xex` has room for about 12 KB of level data (the 6 KB at `$0700`, 2.8 KB above the title song, `LEVELS_HI`, and about
3 KB after the code, `LEVELS2`: the maps fill them in that order, and the level tables stay at `$0700`); the cartridge has 80 KB, so a few
hundred levels (the level number is a byte, so 255 at most). The game itself is unchanged: it runs from RAM, the same code as the `.xex`.

The window is `$A000-$BFFF` (8 KB); writing to `$D500+n` shows bank `n` there. The 16 banks:

| Bank | Holds |
| --- | --- |
| 0 | boot: the cartridge header at `$BFFA` (run address, `$BFFD` = 4 so the OS starts it) and a small stub that copies the game into RAM |
| 1 | home: the character set, the title song's module (`$A400`) and the packed title picture (`$B600`); shown at all times except while a level is copied |
| 2-4 | the program (`$2000-...`) and the title song's player (at `$7800` here: the `.xex` puts it at `$9C00`, which a cartridge covers), copied to RAM at start |
| 5-14 | the levels, never split between banks (`render_levels_cart`); one is copied to `$0700` when it starts (`fetch_level`) |
| 15 | a second copy of the boot bank, for the cartridges and emulators that start at the last bank |

Everything that reads a level reads it from `$0700`, as it does in the `.xex`, so the game's code does not know which build it is.
Any other 8 KB bank-switched type works the same way with a different header: with `mkcart.py` the 1 MB type (42) takes the same
image unchanged (only `$D500-$D50F` is written) and a 1 MB image with more level banks needs `CART_LEVEL_BANKS` and `LEVEL_BANKS`
raised. `task build-cart-test` builds the same cartridge with the joystick read from RAM; the emulator tests run on it with
`ATARI_IMAGE=build/atarigame-cart-test.car ATARI_LABELS=build/cart-test/game.lbl python3 -m unittest tests.test_game`, and
`tests/test_cart.py` checks the packing, the ROM and that every level comes out of its bank intact.

## The disk

`task build-disk` makes `build/atarigame.atr`, a 90 KB single density disk holding the game as `AUTORUN.SYS` in DOS 2's file system, with
**every** level in `assets/levels/` (`task build-disk DISK_LEVELS=level1,level3` for just those). It is the same game as the `.xex`; only
the layout differs, because DOS lives at `$0700-$1CFF` and nothing may load below `$2000` (`cfg/atari-disk.cfg`, `ca65 -D DISK`):

| | `.xex` | disk |
| --- | --- | --- |
| maps | `$0700-$1EDF`, with the level tables | in free memory (see below); the tables are at `$7800` |
| RAM of slides, blades, buttons | `$1EE0-$1FFF` | `$6900-$6A1F` |
| BASIC | out (the emulator is started with `-nobasic`) | the game switches it off itself (`PORTB` bit 1, `BASICF`) |

**The levels are not assembled into the disk's program.** `ca65` and `ld65` leave it with no maps, only room for them: `LVTAB` at
`$7800` holds the tables that say which maps there are and where (13 tables of `LEVEL_MAX` = 32 bytes, and `wrap_tab`: how many maps, and
how many the attract mode plays), and three areas of free memory hold the maps: the rest of `$7800-$7FFF`, `$A800-$B34F` above the title
song, and whatever is left after the code up to the character set at `$6000`. `tools/lvpack.py` packs the levels into those areas in
level number order (none is split between two areas), fills in the tables and writes the `.xex`; it also writes
`build/disk/template.json`, the program, the boot sectors and where the tables and areas are. That leaves room for about 20 levels (up to 32
by the tables); the packer says if they do not fit.

### Making a disk in the browser

Because only the tables and the maps differ between disks, the editor can make one with no server and no assembler. **Make a disk...** in
its side panel (also on the published GitHub Pages copy) lists the levels, in number order, with how much room each takes; tick the ones you
want (a level that would no longer fit can't be ticked) and **Download disk (.atr)**. `web/diskbuild.mjs` does in the page what `lvpack.py`
and `mkatr.py` do, from `template.json` (served as `/api/disk`, and copied to `web/data/disk.json` by `tools/export_pages.py`, which needs
`task build-disk` to have run). The level you have open is included as it is on the board, saved or not. `tests/js/disk.test.mjs` builds
the same disks with the Python tools and compares every byte, and `tests/test_disk.py` boots disks with all, two and one of the levels in
atari800.

There are two ways to boot it:

- **On its own** (`task build-disk`): the disk's boot sectors are `tools/diskboot.s`, a loader that follows the sector chain of `AUTORUN.SYS`
  as DOS would and starts the game. No DOS is on it. (Loading is about 172 sectors, like any 21 KB program.)
- **On a DOS disk of yours** (`task build-disk DOS=dos25.atr`): the game is added to a copy of a DOS 2.0 / 2.5 disk as `AUTORUN.SYS`
  (replacing one that is there), and DOS loads it at boot. DOS itself is not part of this repository; give `DOS=` any 90 KB or 130 KB
  `.atr` that has `DOS.SYS` on it. `mkatr.py` refuses a program that would load below `$2000`.

`tools/mkatr.py` is the packer (`Disk.add_file`, `read_file`, `delete`: DOS 2's VTOC at sector 360, directory at 361-368, 125 data bytes
a sector). `task build-disk-test` builds the disk with its joystick in RAM; `ATARI_IMAGE=build/atarigame-disk-test.atr
ATARI_LABELS=build/disk-test/atarigame.lbl python3 -m unittest tests.test_game` runs the emulator tests on it, and `tests/test_disk.py`
checks the file system (read back by a second reader), `--base`, the boot loader (atari800 boots the disk through the real OS, then every
segment is compared with the `.xex` and every level is played into) and the level areas. Real drives, and DOS booting it, have not
been tried.

### Level numbers and the cartridge's levels

Every level file says where it comes in the game and whether the cartridge has it, in two comment lines after the first line:

```
#! number: 3
#! cart: yes
```

- **`number`** is 0 to 999.99 (at most two decimals, so `2.5` fits between 2 and 3). **The disk, the `.xex` and the cartridge all play
  their levels from the lowest number to the highest** (ties by file name). Without the line the level takes the last number in its file
  name (`level12` is 12; no digits is 999). Two levels may not share a number.
- **`cart`** is `yes` or `no` (default `no`). The disk and the `.xex` always have every level; the cartridge has the levels marked `yes`.

```sh
task build-cart                          # the levels marked "cart: yes"
task build-cart LEVELS=level1,level4,level5   # just these three, whatever their flags say
task build-cart-test LEVELS=level5,level2     # the same for the test image
```

`LEVELS` is a comma separated list of file names in `assets/levels/` (with or without `.txt`); naming a level that does not exist, twice,
or none is an error. The levels it picks still play by number. It is `python3 tools/build_assets.py --cart-levels NAMES` underneath, which
writes `src/gen/levels_cart.inc` for the cartridge and `levels.inc` with all levels for the `.xex`. (Run `task
build-cart` with no `LEVELS` again to go back to the marked levels; it always regenerates the file.)

**What fits.** The cartridge has ten 8 KB banks for level data, and a level is never split between two banks; the game also keeps each
level's tables in RAM (18 bytes a level, so at most 133 levels). The asset tool stops the cartridge build, and the editor will not tick
"In cartridge" (or save a level that is ticked), when the marked levels would not fit. The editor shows how full the cartridge is.

## Shared levels (the hosted editor)

GitHub Pages is static, so the Pages copy of the editor can look and play but not save. `worker/` is a Cloudflare Worker that serves the same
editor and answers the same `/api/` as `tools/editor_server.py`, with the levels in a D1 database:

- **Anyone** who opens the editor can make a level, and edit and save any level that is not locked. **Everyone** can see every level.
- A **locked** level can be seen, played and duplicated, but nobody can save over it. The six levels that come with the game (`assets/levels`)
  are always locked; the worker lists them from `web/data/` and keeps the levels people make in D1 (`worker/migrations/`).
- The same checks as the local editor apply on save (the level compiles, its number is its own, a level ticked for the cartridge fits). A
  level number can't be shared, so people pick a free one. Last save wins when two people edit the same unlocked level.
- **The lock page** is `/lockbox` on the hosted site. It is not linked from anywhere, but the repository is public, so the name is no secret:
  what protects it is the admin passphrase (the `ADMIN_PASSPHRASE` secret, sent as a `Bearer` header, never a cookie). It lists every
  level with a Locked box. After five wrong passphrases in ten minutes an address has to wait.
- The sprite and colour editors and "Run in emulator" only work in the local editor.

Set it up once (needs `wrangler login`):

```sh
cd worker
wrangler d1 create atarigame                       # copy the database_id it prints into wrangler.jsonc
wrangler d1 migrations apply atarigame --remote
wrangler secret put ADMIN_PASSPHRASE               # the passphrase for /lockbox
python3 ../tools/export_pages.py                   # refreshes web/data (needs `task build-disk` once); the worker serves it
wrangler deploy
```

To try it on your machine: `echo 'ADMIN_PASSPHRASE=anything' > worker/.dev.vars`, `cd worker && wrangler d1 migrations apply atarigame --local &&
wrangler dev` (or `task worker-dev`), then open http://localhost:8787/ and http://localhost:8787/lockbox. After changing levels, tiles or
sprites, run `tools/export_pages.py` again and deploy again so the worker's copy of the built-in levels and tiles is current.
`tests/js/worker.test.mjs` runs the API against SQLite.

## Layout

| Path | What |
| --- | --- |
| `src/main.s` | The whole game (ca65): modes, physics, text, HUD, the attract AI. Zero-page variables are listed at the top. |
| `assets/tiles.txt` | 4x8 tiles, four colours, with the character each one has in level maps and what it does (`solid`, `oneway`, `alt`). The header documents the format. |
| `assets/palette.txt` | The row hues, grey, white, ice blue, score row and background colours as Atari colour bytes, and Mr. Bubble's `player` and `eyes` colours (his third colour is `ice`). Generates `src/gen/palette.inc` (`PAL_PLAYER`, `PAL_EYES`, `PAL_ICE`); the editor gets them through `/api/tiles`. |
| `assets/font.txt` | 3x5 text font (A-Z, 0-9, `- ! ? :`). Ids: digits 16-25, letters 32-57, others from 58. |
| `assets/sprites.txt` | Mr. Bubble's 13 frames (8x16): stand (front, looking right, looking left), lean right and left, squash (front, right, left), stretch (front, right, left) and two pop frames. `#` is body (Player 0, pink), `e` is an eye (Player 3, white, shown only where the body has no pixel), `o` is the third colour (the four missiles as a fifth sprite, behind both, so it shows through their holes; any single pixel: the pupils and the grin). `.` is nothing. |
| `assets/levels/*.txt` | 40x24 maps, played in `#! number:` order (see "Level numbers"). `#` platform, `W` wall, `H` ladder, `*` item, `^` spike, `D` exit door, `@` start, `p` peg, `q` laser peg, `r` `l` `u` `d` sliding platforms, plus the factory parts below. Row 0 is the score row. |
| `assets/splash.txt` | The title picture: 160x176 pixels, one character `0`-`3` per pixel (ANTIC mode E, four colours), editable by hand. Generates `src/gen/splash.inc`. `assets/splash-source.webp` is the picture it was made from. |
| `tools/make_splash.py` | One-off converter (needs Pillow, not part of the build) from a picture to `assets/splash.txt`, plus `--show` to draw a preview PNG of a `splash.txt` (no Pillow). |
| `assets/screens/*.txt` | Full-screen text maps (`title`, `gameover`). Letters/digits come from the font; a lowercase letter is the same glyph in the second text colour; `#` `*` `^` are tiles. Comments start with `#!`. |
| `tools/build_assets.py` | Validates the assets and generates `src/gen/*.inc` (charset with the font merged in, `.charmap` so `.byte "TEXT"` works, the tile flags table, the chutes' thread, sprites, levels with their pegs and level tables, screens). |
| `tools/mkxex.py` | Packs the linker output into an Atari `.xex` with a RUNAD. |
| `tools/mkcart.py`, `tools/cartboot.s` | Pack the cartridge build into banks and a `.car` (with the boot stub). See "The cartridge". |
| `tools/lvpack.py`, `web/diskbuild.mjs` | Put levels into the disk build's free memory and level tables (Python for `task build-disk`, JavaScript for the editor's "Make a disk"; same bytes). See "The disk". |
| `tools/mkatr.py`, `tools/diskboot.s` | Pack the disk build into an `.atr` (DOS 2's file system, as `AUTORUN.SYS`) with a boot loader, or onto a DOS disk of yours. See "The disk". |
| `tools/headless.py` | Runs the game in atari800's monitor with no window, frame by frame, for tests. |
| `cfg/` | ld65 memory layouts (normal and TEST). |
| `tools/levelcheck.py` | Static reachability check for maps (`task check-levels`). |
| `tools/render_level.py` | Draws a compiled level (end caps and all) to a PNG: `python3 tools/render_level.py assets/levels/level4.txt out.png --scale 7`. |
| `tools/editor_server.py` | The small local web server behind the level and sprite editors: serves `web/`, reads and writes `assets/levels/`, `assets/sprites.txt` and Mr. Bubble's colours in `assets/palette.txt`. |
| `web/` | The level editor (plain ES modules, no build step): `editor.mjs` (the page), `model.mjs` (level text and compiling), `engine.js` (the game's rules in JavaScript, for test play), `render.js`, `palette.js`. The sprite editor is `sprites.html` + `sprites.js` (the page) and `spritemodel.js` (parsing, writing, undo, the preview cycles). |
| `tests/` | `test_assets.py` (asset validation, tile flags, end caps, pegs), `test_game.py` (plays the real 6502 code), `test_factory.py` (each factory part and its end caps), `test_levelcheck.py`, `test_editor_server.py` (levels and sprites), `test_engine.py` (the editor's engine against the game in the emulator), `test_js.py` + `tests/js/` (node tests of the editor code), `test_cart.py` (the cartridge: packing, ROM, every level out of its bank, choosing levels), `test_disk.py` (the disk: file system, boot loader, every level). |

## Factory parts

All of these are ordinary tiles in the map; put the character in a level and it works. Solid means you cannot walk
through it and can stand on it (a jump still rises through it: see "Jumping").

| Char | Part | What it does |
| --- | --- | --- |
| `#` | brick | solid |
| `=` | platform | one-way: jump up through it, land on top, walk through it at body height |
| `S` | stair | a thin ledge (the top 3 pixel rows of the tile). Not solid: walk past it, or jump up through it and land on top; a flight of them is climbed by jumping |
| `\` | chute down | a vertical lift: walk into it and it carries you to the end of its column. You cannot leave it early. The fall after that end still kills if it is more than 7 tiles. Not solid, nothing stands on it, you pass through it in the air (see "Chutes") |
| `/` | chute up | press up while you are on it and it carries you to its top, then you hop out onto the platform beside it. Walking onto it without pressing up is just a walk along the platform. Its screw thread turns upwards |
| `{` `<` `(` | belt, left | slow (half a pixel a frame), normal (1), fast (2). Drifts you whether or not you walk. Walking with it adds its speed to yours; walking against it, it pulls at you only 3/8 as hard, so you can always walk onto it and along it, slowly (a normal belt costs you 3/8 of a pixel a frame, a fast one 3/4) |
| `}` `>` `)` | belt, right | the same, to the right |
| `[` `]` | accelerating belt, left / right | starts slow, gains speed every few frames up to fast, resets when you step off |
| `~` | ice | solid; you speed up slowly, turn round slowly and slide a long way after letting go |
| `o` | roller | solid; the same idea as ice with quicker grip, so you stop sooner. The longer the run of rollers under your feet, the harder it grips: it speeds you up by as many 1/16 pixels a frame as it is tiles long, up to 8 (a 1-tile roller is slower to get going than ice, an 8-tile one is almost instant) |
| `T` | trampoline | solid, like a platform, with no dots: walking over it or standing on it does nothing. Land on it from a jump or a fall (from any height) and it bounces you straight back up, no button needed, just high enough to land on the next surface above you (see "Trampolines"). Nothing above you in range: it keeps bouncing you at jump height until you land somewhere else, and the fall still cannot kill you |
| `Z` | teleport | solid, no dots. Tiles of it that touch (sides or above and below) are **one** teleporter. Stand on it (feet on the top of any of its tiles, walking along it counts) for 1 second and you are pixelated away and rebuilt at the next teleporter (see "Teleports") |
| `z` | one-use teleport | the same, but once you have gone from it, all of it turns into a plain platform for good. Still a destination while unused |
| `X` | bomb block | step on it and it flashes for about 0.9 seconds, then explodes. The blast kills you if your feet are within one tile either side and between two tiles above the block and its bottom edge (so a bomb going off over your head, or beside your knees, does nothing), and sets off bomb blocks next to it. The block is gone afterwards |
| `v` | vanishing block | step on it and it flickers for about 0.6 seconds, then goes (you fall); it comes back after about 3.6 seconds, waiting until you are out of the way. Square ends: it gave up its end caps for the button's glyphs |
| `B` | blades | one hazard, always 7 tiles, not solid. The wedges sit open for 2 seconds, then each point walks in (two pixels every tenth of a second) until they meet, and walks back out (a cycle is 3.1 seconds). Touching either blade kills. Open, there are five tiles between the end wedges, room to fall straight through; a fall through a hazard (one in his column, in a row between where the fall began and where he lands) is a safe landing from any height. Put the run in the row he walks through, above a floor. A digit `0`-`7` in the middle (fourth) tile delays that blade by that many half-seconds after the first blade in the level (top to bottom, then left to right). No digit, and it keeps the first blade's time. In the editor, `[` and `]` on a blade set the digit |
| `p` | peg | not a tile: marks where a peg starts. It sits on the platform under it and sweeps the whole platform there (see below), pausing at each end, at half a pixel a frame. The picture faces the way it is going: its face is the outer column with the one blank pixel, on the left going left and on the right going right, and it turns over in place at each end. It pushes you along ahead of it, all the way to the end of the platform and off it, if it is beside your feet; jump over it. A peg on a block above you does not touch you. The platform is read as it is at the moment: when a bomb or vanishing block goes, or a sliding platform moves away, the patrol shortens to the platform that is left (a gap ends it like a wall), and when one slides up to it the patrol grows. A peg left with one tile turns on the spot. At most 2 pegs of either kind per map, each needs a platform at least 2 tiles wide at the start |
| `q` | laser peg | the same patrol and the same push, drawn blue, and the picture faces the way it is going (the towel stays in its own cell, and its right three columns turn over while it moves right). While it is moving toward you and your body crosses any of its eight lines, a red bolt leaves the third pixel row of the sprite and runs that way until it hits any playfield tile. The bolt lasts a fifth of a second, and it does not fire again until you leave that line or the peg stops coming at you. Touching the bolt kills |
| `r` `l` `u` `d` | sliding platform | looks like a normal brick platform. When a jump is on the way down, within two tiles of its top and about to cross it, the whole run steps one tile a frame: `r` right, `l` left, `u` up, `d` down. A line of the same character is one platform. Walking on it, or jumping off it, leaves it where it is. Once it has moved, the landing is gone, and a fall of more than 7 tiles is death the same as any other fall. At most 8 per level, each at most 15 tiles. It stops at another tile or the screen edge |
| `_` | button | solid, any length. Standing on it (feet on its top, any tile of the run) or a falling part resting on it pushes it down, and it sets off whatever it is linked to (see "Buttons and falling parts"). It is the same thing for every tile of the run |

### Buttons and falling parts

A **button** is a run of `_` tiles of any length. It does nothing on its own: a second grid, the **link layer**, says what it
sets off. The level file is the 24 map rows and then, only when something is linked, a line `links:` and 24 more rows of 40
characters from `.12345678ABCDEFGH`, with the same size as the map:

- A digit `1`-`8` over a button tile puts that run in that group (a run is split wherever the group changes).
- The same digit over a bomb block (`X`), a vanishing block (`v`) or a sliding platform (`r` `l` `u` `d`) means that group
  sets it off: a bomb or vanishing **run** (touching ones in a row, one length) is lit tile by tile as if you had stepped on
  it, and a **sliding platform** steps away as a whole. A slide a button controls is the button's: a jump no longer moves it.
- A letter `A`-`H` over tiles marks a **falling part** released by group `1`-`8` (`A` is group 1). Each part (the 4-connected
  tiles of one letter) must be a full rectangle of tiles that can fall: platforms, thin platforms, walls, ice, rollers,
  belts, spikes, ladders and steps (not on the score row). Nothing else in the map is linked: a letter over a bomb, a door or
  an empty cell is refused.

A button is **down** while you stand on it (feet on its top row) or a falling part rests on it (the part's bottom row is
the row above the button and they overlap in columns). It fires its group on the step that takes it from up to down, and
every time you step on again. A falling part that lands on a button keeps it down for good; you must step off one you stand on, so a button
the part has not hit comes up when you leave. The whole run is redrawn as the pressed frame (`BUTTON_DOWN`, never
placed in a map) while it is down.

A **falling part** waits until a button of its group is pressed. Then the whole rectangle drops one row a frame, as a sliding
platform steps, while every cell under it is empty (it falls through nothing: an item, a tile or the floor stops
it). It stays where it lands. If it comes down on you (its rectangle overlaps your body) you die. A part dropped off the
screen's bottom row stops at the bottom.

Limits: 8 buttons, 24 link entries (a bomb or vanish run, or a slide, or a part, is one each), 8 falling parts, and the
game keeps only 8 bomb or vanishing blocks lit at once, so a very long bomb run set off by a button lights its first eight tiles
and leaves the rest. Editor: draw a button (the palette's *Buttons and falling* group, or the stamp). The editor gives it the next free
group and asks what it sets off: click a bomb block, a vanishing block or a sliding platform, or drag a box over blocks to make
them fall (click the same thing again to unlink it). `Enter` or `Esc` finishes; the *link* tool in the palette re-opens a button.
Linked cells are tinted by group, with the digit on what is set off and a down arrow with the digit on what falls. The checks
warn about a button with no group, one that sets nothing off, and a group nothing is set by.

### End caps

Every platform type has a left end, a right end and a both-ends look (`cap` lines in `assets/tiles.txt`). You never
write them in a map: where a tile's left or right neighbour is a different tile (the screen edge counts as the same)
`tools/build_assets.py` swaps in the cap, so `##########` gives a brick run with rounded ends and `>>>>>` a belt with
bevelled ones. The game treats a cap as the plain tile (`tile_canon` in `src/gen/tileflags.inc`), so rules, the AI and
`levelcheck` never see the difference; belt caps animate with their belt, and a bomb or vanishing block puts back the
exact byte it had. Caps are art only. To change one, edit its rows in `tiles.txt` (or delete the rows to have the tool
round off the plain tile again). One limitation: while a vanishing or bomb block is gone, its neighbours keep the end cap
they were built with, so the gap's edges look unchanged until it returns.

### Chutes

Chutes are vertical lifts, one tile wide, in two kinds: `\` is the **down chute** (`SLIDE_R`, "Chute down" in the editor) and
`/` is the **up chute** (`SLIDE_L`, "Chute up"). They are not solid, not one-way and not a surface: nothing stands on them,
and in the air (a jump, a fall) you pass straight through them. They only catch you when you are *walking* (the ground
state) into one. A **down** chute catches you from under your feet (`py+16`, a chute that fills a gap in the floor). At your body rows alone (it stands on the floor you walk on) it has nowhere to take you, so you walk through it. An **up** chute does not grab you as you walk: it is a walk along the platform unless you are holding up while you are on the chute tile (your body rows, or the tile under your feet), and only then does it carry you. Once caught you are locked in (`S_RIDE`, joystick
ignored, he stands facing the way he last went and does not turn) and snapped to the tile column (`(px+2) & $FC`), and
carried 2 pixels a frame to the end of the column:

- **Down**: `py += 2` while a chute is under your feet. Below the last tile you are released into normal physics (`S_AIR`,
  `fall` = 0) and land on whatever is there, or keep falling. You cannot step off or jump out before that end. The chute itself does not count as a fall: the 7 tiles start when it ends, so a landing within 7 tiles of the last tile is safe and a longer drop after it kills. The ride starts in the floor (a platform whose gap the chute
  fills, with room to land below the last tile): a down chute caught from its body rows alone (it stands on the floor you
  walk on) has nowhere to take you, so it is simply walked through rather than snapping you back every frame.
- **Up**: only when you press up while you are on the chute. Then `py -= 2` while a chute is at your feet row. When your feet are level with the top of the top tile you hop out
  in the direction you faced (a short jump from the jump table, `HOP_JT`, with 4 pixels of forced sideways drift,
  `HOP_FRAMES`) and land on the platform beside the top, so put a platform level with the top tile.

Chutes must be isolated, single-wide vertical runs of one kind: `task check-levels` (and the editor's check list) rejects
a chute with another chute in the neighbouring columns at the rows above, level with and below it (diagonals and
side-by-side layouts), and an up chute stacked on a down chute.

A chute is drawn as a screw thread: a diagonal stroke two pixels wide that crosses the tile and carries on in the tile
below, so a stack of chutes is one unbroken thread with no seams. One turn of the thread is
16 rows, two tiles, so each chute is a pair in `assets/tiles.txt`: the plain tile (`SLIDE_R` id 14, `SLIDE_L` id 15) and
its `twin` (`SLIDE_R_B` id 123, `SLIDE_L_B` id 124), which holds the next 8 rows. You write one character in a map; the asset
tool (and the editor) puts the twin on every odd screen row, so tiles alternate plain, twin, plain, twin down a stack. Like
caps and dots, a twin is the plain tile to the game (`tile_canon`).

To make it turn, the game rewrites the four glyphs every second frame (`animate_chutes` in `src/main.s`, reusing the
belts' trick of changing the character set): the 16 rows move one row further along the stack each time and come round
every 32 frames, with no state in RAM (the phase is read from the frame counter). The down chute's thread travels down the
stack, the up chute's travels up. `build_assets.py` writes the thread to `src/gen/helix.inc` (from the art of the four tiles, so
changing the art in `tiles.txt` is all it takes); `web/render.js` (`chuteFrame(helix, tick, up)`), `tools/render_level.py --tick N` and
`build_assets.chute_frame(helix, tick, up)` do the same sum, and the tests check they agree.

### Trampolines

A trampoline (`T`, `TRAMPOLINE`) is a solid platform whose middle tiles are just the mat (a two line thick rubber band at the top of the tile, nothing below) and whose end caps are the posts it is anchored to, with the spring legs (ids 26-29: the tile and its three end caps; no dot version, so no dots). Walking, standing and jumping off it are as on any platform. The
bounce happens on the air-to-ground transition (`try_bounce` in `src/main.s`, `tryBounce` in `web/engine.js`) from any fall, whether or not it began with a jump. The zero-page flag `jumped` is set when fire starts a jump on the ground and when a bounce starts (so a bounce counts as a jump) and cleared by every landing that is not a bounce, by walking or being pushed (peg, belt) off an edge, by grabbing a ladder or entering a chute, and on level start, so the hop out of an up chute does not count. When
`air_fall` lands him and the tile under the middle of his feet, else under either foot (the belt probe order), is a
trampoline, it looks up from that tile row by row, at most `BOUNCE_ROWS` (14) rows and never above pixel line 24 (tile
row 3: a surface higher could not be landed on, because the score row is the ceiling). In each row it tries `px+2`,
`px` and `px+3` with `tile_standable`. The target is the nearest surface at least 2 tiles up: a one-tile stub (a pad or a
post just above the mat) does not hide the platform above it, which is what left a single tile of a run dead while the
tiles beside it launched. If his own columns have nothing that tall, it looks `BOUNCE_NEAR` (3) tiles to either side, so
a ceiling that stops a tile or two short of where he landed still throws him and he can steer onto it. A solid tile of
any kind counts (brick, wall, ice, roller, belt, bomb or vanishing block, another trampoline), and so does the top of a
one-way platform or step or of a ladder. If there is one, `k` rows up, he is thrown up with a rise of at least `8k + 8` pixels, so the apex clears
the target's top by a tile (8 to 10 pixels): that is the end of an ordinary jump (`jump_dy` from index 6: 17 pixels)
preceded by `bounce_n[k]` extra frames of 3 pixels (`bn`, a new zero-page byte; `jt` stays at 6 meanwhile), and the
table is `ceil((8k - 9) / 3)`. As in every jump, rising ignores everything above him. A sideways jump's bounce keeps
that direction, so the stick cannot turn it around; a straight jump or a fall onto the mat still steers freely;
on the way down he lands on the first surface, which is the target (a surface directly stacked above the target
within the 8-10 pixel margin may be landed on instead). He is caught however far he fell: a fall of more than 7 tiles
(56 pixels) kills on any other landing, and a trampoline is the only exception. With nothing above him he still bounces, 26 pixels, and every landing back on the mat bounces again until he lands somewhere else (steer off it, or onto a surface the bounce can reach). The height is chosen once for that trampoline row and stays there while he steers along it: a higher or lower platform to either side does not change it. A trampoline on another row, or a new bounce after he has landed off this one, chooses again. Walking across it never bounces.
Range and rows are constants: `BOUNCE_ROWS`, `BOUNCE_TOP` (`web/engine.js` has the same, and `bounce_n` / `BOUNCE_N`). The bounce only decides how far he rises; the way down is the usual slow fall (see "Jumping").

**The rubber band.** When a bounce starts, the mat of the whole connected run he landed on (the trampoline tiles on that row
either side of the one under him, caps counted) animates like a stretched rubber band: `tramp_start` finds the run's ends and
the column he landed in, and `tramp_anim` (every frame of play, after `update_timed`; `trampAnim` in `web/engine.js`) steps
through `tramp_amp` (`TRAMP_AMP`), two frames per step, 26 frames in all: it sags 1, 2, 3 lines, holds, comes back up, springs
past plain (the band stretched taut and thin), sags a little again, goes taut once more and settles (the last step is plain).
The pictures are extra tiles, so only that run's *screen* tiles change (like a vanishing block): `TRAMPOLINE_S1`, `_S2`, `_S3` (the
mat 1, 2, 3 lines lower; ids 30, 31, 62) and `TRAMPOLINE_TAUT` (id 63), `frame` lines in `assets/tiles.txt`. The sag of a middle
tile is the smallest of the amplitude, one more than its distance from the end of the run (so it tapers to the posts) and
3 minus half its distance from where he landed (deepest there, at least 1): `tramp_draw`. The end caps never change; a run of
caps only (one or two tiles) has no mat to stretch and stays still. Other trampolines on the screen do not move; the game
treats every picture as the trampoline (`tile_canon` maps a `frame` tile to its tile, like caps and dots), so `get_tile`,
the bounce, `levelcheck` and the AI see `TRAMPOLINE` throughout, and gameplay is unchanged. A bounce on another run (or the
same again) puts the old one back first; `timed_reset` (every level start and respawn) clears it, and the map is copied
afresh anyway. The state is zero-page `tr_t` (0 = idle), `tr_row`, `tr_l`, `tr_r`, `tr_c`. The editor's test play shows it
(it draws the engine's map); `tools/render_level.py` draws the plain art.
`tools/levelcheck.py` treats a landing cell on a trampoline (standing on it he can always jump up and land again, which bounces) as reaching the first surface above it (cells on that row
within the bounce's air time), and does not claim anything more. The attract AI knows nothing of trampolines (it
ignores them); no shipped map has one yet.

### Teleports

`Z` (`TELEPORT`, id 125) and `z` (`TELEPORT_ONCE`, id 126) are solid, single-tile parts with no end caps and no dots, drawn
as a pad with two rows of dots on top that glow (ice blue in place of white, `glow` flag in `assets/tiles.txt`).

- **A teleporter** is a set of tiles of the same kind joined by an edge (4-connected, at most 64 tiles). Each has a
  *first tile*: the top-most, then left-most one. A group with both kinds in it is an error.
- **Charging**: with his feet on top of any tile of a teleporter, grounded, `fps` frames (1 second: 60 NTSC, 50 PAL) in a
  row, he teleports. Walking along it keeps counting; jumping, falling or stepping off starts over. While he charges the
  pad flickers between its two colours every 4 frames, and is plain again if he leaves. After arriving he must leave the
  ground (jump or walk off) before the pad he landed on charges again, or he would go straight back.
- **Where to**: teleporters are ordered by their first tile in reading order (row, then column); he goes to the next one,
  the last to the first, skipping one-use ones that have been used. With no other teleporter left nothing happens. He is
  rebuilt standing on the first tile of the destination. The count of teleporters is taken from the screen map, so it
  tracks what has been used.
- **One-use**: when he leaves it, the whole group turns into plain `BRICK` (map-only: `begin_level` copies the whole
  map afresh on every level start and respawn, which restores it). It is skipped as a destination from then on.
- **The dissolve** (mode `M_TELE`, 32 frames): 16 frames taking the picture out in a 4x4 ordered dither, over the body
  (Player 0), eyes (Player 3) and the third colour (missiles), the move on the 17th, 16 frames building it up again.
  Input is ignored, hazards do not act, pegs and fuses wait. The masks are `src/gen/dissolve.inc` (17 steps).
- **Checks**: the asset tool, `levelcheck` and the editor refuse a level with exactly one teleporter, a group of both
  kinds, a first tile without two clear tiles above it (no room to stand and be rebuilt), or a group over 64 tiles.
  `levelcheck` adds an edge from every tile of a teleporter to the next one's first tile (first trips only: it does not
  model one-use ones being gone, so it never claims more is reachable than is). The attract AI ignores teleporters.
- **Slots**: ids 125 and 126 are the two tiles; 127 is kept as the marker the flood fill (a runtime walk of the screen
  map, so levels poked into RAM work) writes while it scans, and is cleaned afterwards; no existing tile was removed. The
  glow is the alt-colour bit (map byte + 128) of the same id, so it takes no further slot.
- State: zero page `tp_t` (frames charged), `tp_lock`, `tp_s4` (dissolve mask row offset, 0 = whole) and temporaries
  `tp_*`; BSS `tp_a`, `tp_b`, `tp_n`, `tp_hr`, `tp_hc` (group scan).

### Jumping

A jump rises 34 pixels (`jump_dy` in `src/main.s`, `JUMP_DY` in `web/engine.js` and `web/spritemodel.js`; four tiles up
reach, `JUMP_REACH` in `tools/levelcheck.py`), and the way down is slower than the way up, so he floats back down
(`air_fall`, `airFall`): the pixels a frame depend on `fall`, the pixels fallen since the apex: 1 a frame for the first
`FALL_SLOW` (4) pixels, then the pattern 1, 1, 2 (`fall` bit 1 clear = 2 pixels) up to `FALL_FAST` (16), then 2 a frame as before.
A 34 pixel jump takes 16 frames up and about 22 down. Holding left or right at takeoff carries him sideways for the whole jump at thirteen pixels across every twenty frames (a flat jump of 26 pixels), one hold at a time so the arc stays smooth. He does not drop straight once he is back at the height he left. A jump in place does not drift. Ladders, stairs and chutes do not bend that arc. They are not solid, a jump is not pulled onto a ladder, a chute does not catch him in the air, and the top of a ladder does not stop a jump either: he passes over it and keeps going. He still lands on a step, and a walk can still step onto the top of a ladder. Every jump is committed as it leaves the ground: that direction, or straight up if neither was held. The stick cannot turn him, stop him, or put him on a ladder until he lands. A walk off a ledge still follows the stick. A trampoline bounce keeps a sideways jump's direction, so holding the other way does not turn it around; a straight jump or a fall onto the mat can still be steered off it. `fall` still
counts pixels, so the lethal distance is more than 7 tiles (56 pixels) below the platform he left. On a jump or a bounce that platform is the one he took off from, not the top of the arc: rising above it does not count, and landing back at that height, or up to 7 tiles below it, is safe. A walk off a ledge is already measured from the ledge. A trampoline is the only landing that survives a longer fall. A down chute is not a fall while he is on it: the 7 tiles start at its last tile. `tools/levelcheck.py` computes its
jump reach (`JUMP_REACH`) and the bounce's from the same fall (`fall_frames`). The sprite editor's jump preview uses the same descent. While rising nothing above him matters: no head bump on bricks, walls, bombs,
one-way platforms or chutes, he simply overlays them (only the score row is a ceiling). Sideways collisions stay as they were (a brick
beside him blocks him), with one exception so he is never stuck: at a body row where he is already inside a solid on the
edge he is on, he can slide on (he rose into a block and slides about in it and out of it). Falling, he lands on the first solid or one-way surface under his feet
as before, but never inside a solid: if a solid tile is at the lowest row of his body (`py+15`) he keeps falling until he is clear,
so a block he rose into lets him fall out of its bottom (or land on its top if his feet got above it).

**Items are taken at his level only.** Rising through a tile does not collect what is in it. An item is picked up only
when it is in the row of his feet (the point 13 pixels below `py`; the head and the middle of his body never take one)
and he is not rising (the up phase of a jump or of the hop out of an up chute, or a ride up a chute). Walking, standing,
climbing, riding down and falling all take it. So you walk into an item on your own floor, you take an item on a ledge by
landing or standing on that ledge, and an item hanging at head height over the floor cannot be taken by walking or jumping
under it (put something under it to stand on). Dots are unchanged (eaten when standing on their tile). `check_tiles` in
`src/main.s` and `checkTiles` in `web/engine.js`; the door is still entered by any overlap.

Notes for map builders:

- Bomb blocks and vanishing blocks in the bottom row leave a one-tile hole you can walk out of, not a pit: put them on
  upper floors.
- A peg (`p`) sweeps the whole platform under its starting tile, so give it a block of its own (a floating block, or a short
  ledge) rather than a full-width floor. The platform is the run of tiles of **any** kind on the line under the peg (bricks,
  one-way platforms, steps, belts, ice, rollers, bomb and vanishing blocks, spikes, ladders, chutes, walls), from the gap
  before to the gap after: empty space, an item or the exit door ends it, and so does a solid tile in the peg's own row
  (a wall it would bump into); a step, spike or ladder standing on the platform does not. Its push is not stopped by what is
  in the run: it carries him clear of the peg in one go (up to 4 pixels, so a fast belt dragging him back never wins), and
  at the end of its run it gives one more push the way it was going before it turns round, so he ends up off the end and
  not on its last pixel. A solid beside him (a wall) still stops him as it stops any walk, and what is under his feet still
  applies (a spike at his feet still kills: pushed over, not made immune; a gap in the floor still drops him). A laser peg (`q`) does all of that and also fires: blue, facing the way it is moving, with a red bolt from the third pixel row of the sprite while it is coming toward you on its own lines. Any tile stops the bolt, and the bolt itself lasts a fifth of a second.
- A spike tile is two white-tipped needles on a solid base, drawn from the second line of the tile (7 lines; it used
  to start at the third). It hurts from the line its tips are on down: only his feet count, as before, and the check
  (`SPIKE_TOP` in `main.s` and `engine.js`, `check_tiles`) is that line, one pixel more height than the old rule.
- A spike needs three clear tiles above it to be jumpable. `task check-levels` flags spikes that have not.
- Fuses and rests are counted in frames, so the times above are for 50 Hz PAL (what atari800 runs here) and are a sixth
  shorter on NTSC.
- Durations and speeds are constants at the top of `src/main.s` (`FUSE_EXPL`, `FUSE_VANISH`, `VANISH_BACK`, `PEG_WAIT`,
  `SLICK_MAX`, and the belt tables `conv_spd`, `slick_acc`...).
- To add a tile, add it to `assets/tiles.txt` (ids 0-15, 26-31, 62-126 are in use; only 127 is left, and the teleports' flood fill uses it as its marker, see the header of that file; a `glow` flag makes bit 7 of the byte a flickering twin of a solid tile; a `frame` line adds a picture only the game puts on the screen, as the trampoline's rubber band does; an alt-colour tile is stored with bit 7
  set, so its map byte is its id plus 128) and give it behaviour in `main.s` if it needs any; flags alone make it solid
  or one-way.

`tools/levelcheck.py` models a competent player (walk, stairs, ladders, chutes, jumps up to three tiles and across up to four, drops up
to eight tiles) and reports items it cannot reach (an item counts only if he can *stand* in its row, with his feet on the
row under it, in its column or a neighbour, or climb past it on a ladder: a jump up into it from below does not take it; the door keeps the old overlap reach) and chutes that are not single-wide vertical runs. It is an approximation: it ignores pegs, treats bomb and vanishing
blocks as solid, treats a sliding platform as an ordinary floor (it does not slide it out from under a jump), and cannot tell you a map is fair.

Adding a level: drop `assets/levels/levelN.txt` next to the others; it is picked up automatically. A level must have
exactly one `@` and at least one `*`. For the attract AI to be able to play it (the tests run it on every map listed in
`DEMO_LEVELS`, so the test suite will tell you), keep items standing on floors, connect floors with ladders, and keep
spikes a few tiles away from ladders, items and the edges of gaps. Maps from 4 on use the factory parts, which the AI does not understand,
so the attract mode only plays the first `DEMO_LEVELS` (3) maps; the others are checked by `task check-levels` and the
component tests.

## Level editor

```sh
task editor        # starts tools/editor_server.py and opens http://localhost:8765/
```

Build a level by dragging parts from the palette onto the board (or click a part, then click or drag on the board):

- **Palette** (each swatch is a little scene compiled and drawn like the playfield: capsule ends, dots, the row's colours, the whole 2x3 door): platforms, belts (left and right, four speeds), ice, rollers, teleports (two tiles, a short stamp each), ladders, stairs, chutes, spikes, bomb and
  vanishing blocks, buttons (and the link tool), pegs, items and the player start, plus ready-made **stamps** (a trampoline, always one piece of 6 tiles, a blade hazard, always one piece of 7, a belt run, a flight of stairs, a block
  with a peg already on it). A trampoline is not a paint tile: dropping the stamp lays all 6, and erasing or moving it takes the whole run. Blades work the same way, and `[` `]` on one sets how many half-seconds after the first blade it closes. `Shift`+drag fills a rectangle, the right mouse button erases, `V` is a select tool (drag a
  selection to move it, `Alt`+drag or `Cmd/Ctrl+C` to copy, `Delete` to clear). `Cmd/Ctrl+Z` undoes. Row 0 belongs to the
  score display.
- **Test play**: `P` plays the level in the page with the game's own rules (arrows or WASD move, `Space` or `Z` jumps,
  `R` restarts, `Esc` returns to editing). `Shift+P` starts you at the cell under the mouse, to try the far end of a big
  map. Pegs, belts, ice, bombs, vanishing blocks, spikes, lives, death, spawn and clearing all work.
- **Checks** on the right update as you edit: the problems that would stop the game accepting the level (no start, no
  items, a peg with nothing under it, a lone teleporter, a teleporter of both kinds, no room over a teleporter's first tile) and the `levelcheck` reachability warnings. Click one to find it on the board.
- **Save to game** writes `assets/levels/<name>.txt` (only if the game's own asset tool accepts it). Set the **Level number** (the order the
  levels are played in, on the disk and the cartridge) and tick **In cartridge** to put the level on the cartridge build: the box refuses
  when no more levels would fit. A new level gets the next number after the last. Then `task build` or `task run`, or press **Run in emulator**,
  which saves, builds and opens the game on that map. Your unsaved work is also kept in the browser, so a closed tab does
  not lose it. **Download** and **Import** move level files by hand.

Security: the server listens on 127.0.0.1 only, answers only requests for `localhost`, refuses to save unless the request
carries the editor's own header (so another web page cannot save through your browser), accepts level names that are
lowercase letters, digits and underscores, and writes only inside `assets/levels/`.

The test play is a **port** of the game's rules to JavaScript (`web/engine.js`), not the 6502 code. To keep the two
honest, `tests/test_engine.py` plays the same scripted joystick input on the real game in the emulator and on the port,
and compares the player, the screen map and the pegs after every stretch of input: on all five shipped maps from the start,
from random standing places and from places on the pegs' blocks, and on randomly generated maps that mix every part. If you
change a rule in `main.s`, change `engine.js` and let that test tell you if they have drifted. The editor compiles levels
(end caps, dots, the door, pegs, item counts) the same way as `build_assets.py`, which `CompileParity` in the same file checks on every level.

## Sprite editor

`task editor`, then click **Sprite editor** in the level editor's top bar (or open `http://localhost:8765/sprites.html`).
It edits `assets/sprites.txt`, Mr. Bubble's 13 frames of 8x16 pixels:

- **Frames** on the left, each with a thumbnail and the name it has in `sprites.txt`; a dot marks frames that differ from
  what is saved. The big grid edits the selected frame: left button paints with the selected tool (**Body** `B`/`1`: pink,
  Player 0; **Eye** `E`/`2`: white, Player 3, which sits behind the body and shows only where the body has no pixel;
  **Third** `O`/`3`: the third colour (missiles, behind both), painted one pixel at a time like the others; **Erase** `X`/`4`), the right button erases, and a fast drag fills every cell in between. Zoom, a grid, a 2:1 "TV shape"
  for the pixels, and guides (the 4 pixel wide physics box he collides with, and the line `PLAYER_FLOAT` lines above his
  feet) are options under the grid.
- **Colours**: the three colours as swatches (body = `player`, eyes, third = `ice`, which the ice tiles and the exit door
  share) and the Atari palette (16 hues x 8 luminances) to pick from; the previews follow at once. **Save colours** (and
  **Save to game**, if they changed) sends them to `PUT /api/palette`, which validates them (a colour byte 0-255 with an even
  luminance) and rewrites just those lines of `assets/palette.txt`, comments and all.
- **In the game** shows the frame at 1x and 4x the way the screen does: pink body, white eyes, pupils and the grin in the third colour
  over black, standing `PLAYER_FLOAT` pixels above a floor. **Animation** loops the real frame choices of `choose_frame`:
  walk right and left (stand, lean), jump (squash, stretch, land, with the rise of the game's jump table), jump right and
  left, look around and the death pop. Play/pause (`Space`), speed and size are options.
- **Frame tools**: copy and paste a frame (`Cmd/Ctrl+C`/`V`), clear, revert to what is saved, flip (`H`), nudge the picture a
  pixel (`Shift`+arrows; all three colours move together), and **Mirror to the other side** (`M`), which overwrites the right/left counterpart of the
  selected frame (`stand_right` <-> `stand_left`, `lean_*`, `squash_*`, `stretch_*`) with its mirror image. Undo/redo
  (`Cmd/Ctrl+Z`, `Shift+Cmd/Ctrl+Z`) cover every stroke and every frame operation.
- **Save to game** (`Cmd/Ctrl+S`) sends the frames to `PUT /api/sprites`, which writes the pixel rows into
  `assets/sprites.txt` and leaves everything else in the file (the header comment, blank lines, the `frame` lines)
  exactly as it was. The server refuses, with a message that says which frame and row, anything `tools/build_assets.py`
  would refuse (rows of 8 characters of `#`, `.`, `e` and `o`, with `o` free to be any pixel; exactly 16 rows) and what the game relies on: the same number of
  frames with the same names in the same order (`main.s` picks a frame by its place in the list), (rows may be empty). Then `task build` / `task run`. The level editor
  re-reads the frames whenever its page comes back to the front, so its test play and start marker show the saved ones.
  Unsaved sprite work is kept in the browser like unsaved levels; **Download .txt** and **Reload from game** are there too.

## The attract AI

`ai_input` in `src/main.s` produces the same joystick bits a person would. It picks the cheapest item (columns apart
+ 8 per row apart, so items on its own floor come first), walks to it, and when the item is on another floor walks to
the nearest ladder that leads there, lines up and climbs. It jumps a spike when it sees one 7 pixels ahead and a gap
when the next step would leave nothing under it. Dots are targets as well (it stands in the cell above the dotted tile),
and once everything is collected the open door is the target.

## How the tests work

`task build-test` builds with `-D TEST`, which reads the joystick from RAM instead of the hardware. `headless.py`
starts atari800 with its monitor on a pipe and a breakpoint on the `frame_end` label, so each `Game.step()` is exactly
one frame (and `Game.run(n)` pipelines many). Tests inject joystick state, then read the game's variables and the
screen and sprite memory. They cover the physics, the title, the spawn/death/clear animations, lives, game over,
hi-score, the score row, dots and the door, the 30-second attract run, and the AI clearing maps 1-3 (dots, items, door) without dying. `test_engine.py` also checks that the colour tables the game's display-list interrupt loads are the editor's colours for every level, and that the interrupt fires once per row, every frame. `test_factory.py` builds small arenas
by poking tiles into screen RAM and checks each part (platform jump-through, stairs as ledges you walk past and jump onto, chutes that carry you down and up (and are walked and jumped through otherwise), jumps that rise through blocks, trampoline bounces (walking over, landing, nothing above, long falls, repeat), belt speeds and
direction, acceleration and reset, ice and roller glide, the thread of the chutes in the character set turning one row at a time, down for one chute and up for the other, vanishing and bomb timing and chain reaction, peg
start/sweep/push/jump-over, teleporter timing, order, one-use and the dissolve) and that maps 4 and 5 load. They are skipped if
atari800 or the test build is missing. `test_engine.py` (see "Level editor") replays scripted input on both the game and the
editor's JavaScript engine; `task test-js` runs just the node tests, which need no emulator.

## What is not verified

The level editor's page was exercised in Cursor's built-in browser (Chromium): loading, painting, dropping parts, undo,
select and move, saving, and a test play with key presses. The sprite editor's page was loaded there against a throwaway copy of
the assets: painting, undo, mirroring, saving (the written file compared with the original), the frame list and the animated
preview. Its model and the server endpoint have automated tests; dragging with a real mouse, the keyboard shortcuts and other
browsers were not tried. Other browsers, touch screens, and the feel of real-time
play with a physical keyboard have not been tried, and test play has no sound.

The headless tests check game logic and what is written to screen and player memory, including the per-row colour
tables and that the display-list interrupt runs 23 times a frame. They do **not** check what ANTIC/GTIA actually draws:
what the title picture looks like on a real Atari or in the emulator (the display list, the load-memory-scans, the colours, the preview's pixel shape and the text-row colour change under the picture were checked in memory and in a PNG, never on a display), whether the colour changes land cleanly at the start of each row (the interrupt waits for the end of the line with `WSYNC`
before writing, so there should be no visible tearing, but nobody has looked), the colours themselves (the editor and
`render_level.py` use atari800's default NTSC palette, so they match that emulator; a real TV can still differ), how the font and animations look, and the vertical offset of the player sprite
(`PM_YOFF` in `main.s`, assumed 32 for a standard-height playfield, and the 2 line float above the surface, with its 1-3 line bob: how smooth and how light it looks) were only reasoned about. The same goes for the
new tiles: their art, the deep blue used for ice and the police box (`COLOR3`, `ice` in `assets/palette.txt`), the door's pixel fade, the moving-pixel belt animation, the chutes' turning thread and the ride (the art, its speed and how it reads on a real display, the two directions, and how the ride and the hop out of an up chute feel), the red pegs and Mr. Bubble, a round pink bubble with white eyes (Player 3 drawn behind Player 0, so the eyes only show where the body has a hole) and the third colour (the four missiles as a fifth sprite with `GPRIOR` bit 4: that the missiles line up with the player, the colour of `COLPF3` and the priority behind the body were checked only in memory, not on a real display or screenshot) have never been
looked at on a real display, and the numbers for speeds, fuses and friction are a first guess to be tuned by playing.
Maps 4 and 5 have not been completed by anything (the AI clears 1-3 in about 1,000 frames each; on 4 and 5 it ran out of its 3,000-frame test budget with 32 and 16 things left, and it never dies): the AI gets round most of both (it climbs the stairs and ladders,
crosses roller, bomb and vanishing blocks) but does not know to jump pegs or ride belts to the end, and nobody has played them. Run `task run` and, if
the player is a few pixels off from the floor (he should hover 2 lines above it), adjust `PM_YOFF` and `PLAYER_FLOAT` (and `FLOAT` in `web/spritemodel.js`).

## Memory map

(The disk build keeps its maps at `$7800-$7FFF` and the RAM of slides, blades and buttons at `$6900-$6A1F`, and loads nothing below `$2000`: see "The disk".)
`$0700-$1EDF` the level maps (zero-run packed, with each level's link tables; the ones that do not fit go to `$A800-$B34F` (`LEVELS_HI`), then follow the code, `LEVELS2`, from about `$53F9`; in the cartridge build this is a buffer holding the one level being played) · `$1EE0-$1FFF` the RAM of slides, blades, and buttons and falling parts · `$2000-$5FFF` code and data (sprites) · `$6000` character set (1 KB aligned) · `$6400` display lists (filled at startup) ·
`$6500` screen (40x24) · `$8000-$9B8F` the title picture once unpacked · `$9C00` the title song (player, then the module at `$A400`: about 800 bytes, trimmed to what plays in the 10 s the title lasts) · `$B600` the packed picture · `$7000` player/missile area (2 KB aligned; the missiles, Mr. Bubble's third colour, at `$7300`; player 0 at `$7400`, the pegs are players 1 and 2 and Mr. Bubble's eyes player 3) · zero page `$80-$F7` · tables for timed tiles, pegs and belt animation at `$0600-$06DF` (the TEST build's joystick bytes are at `$06F0`) · the sliding platforms of the level now on screen at `$1EE0` · the blade list for the level now on screen at `$1F00`.
