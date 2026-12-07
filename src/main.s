; ---------------------------------------------------------------------------
; atarigame - single-screen puzzle/platformer for the Atari XL/XE (ca65)
;
; Screen : ANTIC mode 4, 40x24 tiles of 4x8 pixels (160x192, 4 colours).
; Player : hardware Player 0, 4 pixels wide x 16 lines tall (two tiles high).
; Coordinates: px = 0..156 (colour clocks from the left edge of the playfield),
;              py = 0..191 (scan lines from the top of the playfield).
;
; The game is a small state machine, one handler per frame (see mode_tab):
;   TITLE -> (fire) new_game -> SPAWN -> PLAY -> DYING -> SPAWN ... -> OVER -> TITLE
;                                          \-> CLEAR -> SPAWN (next level)
;   TITLE --(idle 10 s)--> attract mode: the same PLAY/DYING/SPAWN/CLEAR modes driven by an AI
;   (demo = 1) for 30 s, then back to TITLE; fire starts a real game.
; ---------------------------------------------------------------------------

        .setcpu "6502"
        .export start
        .export frame_end                       ; breakpoint target for tools/headless.py
        .exportzp tr_t, tr_l, tr_r, tr_row, tr_c
        .exportzp fps, tp_t, tp_lock, tp_k, tp_c, tp_r, tp_dc, tp_dr, tp_s4
        .exportzp px, py, state, jt, bn, jumped, bk, brow, fbase, hop, hdir, rkind, fall, score, hiscore, left, lives, level, lvlidx
        .exportzp mode, demo, demo_n, timer, mtimer, frame, drawn, deaths, joy, anim, moved, flash
        .exportzp sndk, sndp, sndalt
        .exportzp ai_have, ai_ic, ai_ir, ai_goal
        .exportzp under, vx, vfrac, cfrac, cacc, gtick, pg_n, joyprev, cacc_t, fcount, cdir, pfloat
        .export tp_a, tp_b, tp_n, tp_hr, tp_hc
        .export tt_col, tt_row, tt_t, tt_ph, tt_kind, tt_orig, pg_x, pg_y, pg_min, pg_max, pg_dir, pg_wait, pg_kind, lz_t, cph
        .export bl_n, bl_c, bl_r, bl_o, bl_h, bl_f, bl_s
        .export lk_nb, lk_c, lk_r, lk_l, lk_g, lk_d, lk_nl, lk_p, lk_sl, gv_n, gv_c, gv_r, gv_w, gv_h, gv_on
        .export sl_n, sl_x0, sl_c, sl_r, sl_a
        .export pal0, pal1, pal2, pal3, dli_row, dli_n, ai_kind, door_open, door_dir, door_phase, door_art, face
        .export dot_pitch, dot_lead, dot_echo, item_fx, jump_fx, slide_fx, sndhw

        .include "gen/tiles.inc"
        .include "gen/font.inc"                 ; .charmap: .byte "TEXT" gives glyph ids
        .include "gen/palette.inc"              ; PAL_* colours and pal_hues
        .export dlist, dlist_title, splash, splash_b, dli, dli_title

; ---- OS and hardware registers --------------------------------------------
RTCLOK  = $12           ; frame counter, low byte at RTCLOK+2
ATRACT  = $4D           ; OS attract-mode timer (reset every frame so the OS never dims the colours)
.ifdef DISK
PORTB   = $D301         ; XL/XE memory control: bit 1 clear = BASIC's ROM is in
BASICF  = $03F8         ; OS: 0 = BASIC is wanted after a warm start
.endif
SDMCTL  = $022F
SDLSTL  = $0230
VVBLKD  = $0224         ; deferred vertical-blank vector (the OS has copied its shadow registers when it runs)
SETVBV  = $E45C         ; OS: A = 6 immediate / 7 deferred vector, X = high, Y = low byte of the routine
XITVBV  = $E462         ; OS: the deferred routine ends with a jump here
GPRIOR  = $026F
.ifdef TEST
; Test build: tools/headless.py writes the joystick here instead of the hardware.
STICK0  = $06F0         ; active low: bit0 up, bit1 down, bit2 left, bit3 right
STRIG0  = $06F1         ; 0 = fire pressed
.else
STICK0  = $0278
STRIG0  = $0284
.endif
PCOLR0  = $02C0
PCOLR1  = $02C1
PCOLR2  = $02C2
PCOLR3  = $02C3
COLOR0  = $02C4         ; playfield colour for pixel value 1
COLOR1  = $02C5         ; ... value 2
COLOR2  = $02C6         ; ... value 3
COLOR3  = $02C7         ; ... value 3 in a glyph with bit 7 set (lowercase text)
COLOR4  = $02C8         ; background
CHBAS   = $02F4
VDSLST  = $0200         ; display-list interrupt vector
COLPF0  = $D016         ; hardware colour registers (the DLI changes these per row)
COLPF1  = $D017
COLPF2  = $D018
COLPF3  = $D019
WSYNC   = $D40A
NMIEN   = $D40E
HPOSP0  = $D000
HPOSP1  = $D001         ; HPOSP2 follows: pegs are Player 1 and 2
HPOSP3  = $D003         ; his eyes
HPOSM0  = $D004         ; HPOSM1-3 follow: the four missiles are his third colour (a fifth 8 clock wide sprite)
SIZEP0  = $D008
SIZEM   = $D00C
GRACTL  = $D01D
PAL     = $D014         ; bits 1-3 are zero on a PAL machine
AUDF1   = $D200         ; the four POKEY voices, frequency then control, in order
AUDC1   = $D201
AUDF2   = $D202
AUDC2   = $D203
AUDF3   = $D204
AUDC3   = $D205
AUDF4   = $D206
AUDC4   = $D207
PMBASE  = $D407
; Happy Pokey Stomper (Roland Voss / Triace, 2014). tools/build_song.py places the RMT player
; at $9C00 and the module at $A400. The player keeps its pointers in a_best..tt_j ($CB-$DD).
.ifdef CART
RMT_BASE   = $7800                      ; the cartridge hides everything from $A000 up, so there the player is in RAM at $7800
RMT_VARS   = $9C00                      ; ... and so are its variables
.else
RMT_BASE   = $9C00
RMT_VARS   = $B350
.endif
        .export RMT_BASE, RMT_VARS      ; for tests/test_game.py
RMT_INIT   = RMT_BASE + $0270
RMT_PLAY   = RMT_BASE + $0273
RMT_STOP   = RMT_BASE + $0279
RMT_MODULE = $A400

; ---- memory layout (must match cfg/atari-xex.cfg, cfg/atari-disk.cfg, cfg/atari-cart.cfg) ---------
CHARSET_ADDR = $6000
SCREEN  = $6500         ; 24 rows x 40 columns (1 KB reserved)
SPLASH_TEXT = 22        ; the title's two text rows (22 and 23) are rows of the screen RAM, under the picture
CREDIT_LINES = 8        ; the last lines of the bitmap are not part of the picture: they are shown below the text rows (tools/credit.py)
CREDIT_AT = SPLASH_LINES - CREDIT_LINES   ; the first of them
PMAREA  = $7000         ; 2 KB aligned, single-line resolution
PM0     = PMAREA + $0400
PM_YOFF = 32            ; PM byte index of the first playfield scan line
PM0Y    = PM0 + PM_YOFF
PLAYER_FLOAT = 2        ; he is a bubble: drawn this many scan lines above the surface he stands on (purely visual;
                        ; the physics box is unchanged). Keep equal to FLOAT in web/spritemodel.js and tools/headless.py.
                        ; On top of that he bobs: bob_at gives the float for each of 64 frames (1 to 3 lines,
                        ; PLAYER_FLOAT +/- 1, a slow sine), indexed by the OS frame counter (RTCLOK+2) and kept in pfloat.
PM3Y    = PM0Y + $300     ; Player 3: the eyes
MISSY   = PMAREA + $0300 + PM_YOFF      ; the missiles: 2 bits a line each, M0 in bits 1-0 ... M3 in bits 7-6
; His colours come from assets/palette.txt (gen/palette.inc): PAL_PLAYER (the body, Player 0), PAL_EYES (Player 3) and
; PAL_THIRD (= PAL_ICE: the missiles take the colour of playfield colour 3, which is COLPF3, the ice colour).

; ---- game constants --------------------------------------------------------
S_GROUND = 0
S_AIR    = 1
S_CLIMB  = 2
S_RIDE   = 3            ; carried up or down a chute (joystick ignored until its end)

M_TITLE  = 0
M_PLAY   = 1
M_DYING  = 2
M_SPAWN  = 3
M_CLEAR  = 4
M_OVER   = 5
M_TELE   = 6            ; teleporting: dissolving, moving, rebuilding (see mode_tele)

FR_STAND   = 0          ; sprite frames, in the order of assets/sprites.txt: families of frames, to which
FR_LEAN    = 3          ; `face` (0 front, 1 right, 2 left) is added: stand (3), lean (2: right, left),
FR_SQUASH  = 5          ; squash (3), stretch (3) and the two pop frames
FR_STRETCH = 8
FR_DIE_A   = 11
FR_DIE_B   = 12
HOP_JT      = 11        ; the hop out of the top of an up chute starts this far into the jump table (5 pixels up) ...
HOP_FRAMES  = 4         ; ... and drifts sideways this many pixels (enough to leave the chute's column)
LAND_FRAMES = 4         ; how long he stays squashed after landing
BOUNCE_ROWS = 14        ; a trampoline looks this many tile rows up for something to bounce him to ...
BOUNCE_TOP  = 24        ; ... but not above this line (pixel row 24 = tile row 3: a surface higher could not be landed on)
BOUNCE_NEAR = 3         ; ... and this many tiles to either side, when his own column has no real landing
BOUNCE_JT   = 6         ; a bounce is the jump's last 17 pixels (jump_dy from index 6) after bn frames of 3 pixels each
BOUNCE_OPEN = 2         ; nothing above: bounce_n[2] rises 26 pixels, and the next landing bounces too
FALL_SLOW   = 4         ; falling is slower than rising: the first FALL_SLOW pixels of a fall take a pixel a frame, then up to
FALL_FAST   = 16        ; FALL_FAST it is 1, 1, 2 pixels on successive frames (a pixel and a third a frame), after that 2
SPIKE_TOP   = 1         ; a spike tile's tips are on this line of the tile (assets/tiles.txt): feet below it are hurt
TR_STEPS    = 13        ; the trampoline's mat takes 2 frames on each of these amplitudes (tramp_amp), 26 frames in all
.assert T_TRAMPOLINE_LR - T_TRAMPOLINE_L = 2, error, "the trampoline's three end caps need consecutive ids"
.assert T_TELEPORT = 125 .and T_TELEPORT_ONCE = 126, error, "the flood fill (tp_search) relies on the teleport tiles being 125 and 126 (glow bytes 253, 254) and 127 being free"

JOY_UP    = $01
JOY_DOWN  = $02
JOY_LEFT  = $04
JOY_RIGHT = $08
JOY_FIRE  = $10

F_DOT     = 4           ; tile_flags bit: a platform tile with a dot in it (assets/tiles.txt)

T_CONV_FIRST = T_CONV_R_SLOW    ; the eight belt tiles are consecutive, see assets/tiles.txt
; the exit door: six glyphs with consecutive ids (alt tiles: the map byte is the id + 128), drawn a step at a time
DOOR_GLYPHS  = CHARSET_ADDR + (T_DOOR_BL & $7F) * 8
        .assert (T_DOOR_TR & $7F) - (T_DOOR_BL & $7F) = 5, error, "the six door tiles need consecutive ids"
FADE_STEPS   = 16
CONV_GLYPHS  = CHARSET_ADDR + T_CONV_FIRST * 8
; the chutes' glyphs: each is one of a pair (the plain tile on even screen rows, its twin on odd ones)
CHUTE_R_A    = CHARSET_ADDR + T_SLIDE_R * 8
CHUTE_R_B    = CHARSET_ADDR + T_SLIDE_R_B * 8
CHUTE_L_A    = CHARSET_ADDR + T_SLIDE_L * 8
CHUTE_L_B    = CHARSET_ADDR + T_SLIDE_L_B * 8

KIND_EXPL   = 0         ; timed tiles
KIND_VANISH = 1
PH_FUSE     = 0
PH_GONE     = 1
PH_BOOM     = 2
FUSE_EXPL   = 45        ; frames from stepping on a bomb block to the blast
FUSE_VANISH = 30        ; ... from stepping on a vanishing block until it goes
VANISH_BACK = 180       ; ... until it comes back
CHAIN_FUSE  = 8         ; a bomb block next to a blast goes off this soon
BOOM_FRAMES = 8
PEG_WAIT    = 40        ; frames a peg rests at each end of its block
PEG_BLUE    = $8C       ; a laser peg (kind 1): blue, and the towel turns over in its own cell while it moves right
LASER_RED   = $46       ; its bolt: playfield colour 3 for one scan line (pal3 holds this as a flag)
LASER_BYTE  = $FF       ; glyph 127 with the alt-colour bit, one red row, put over the cells the bolt crosses
ROLLER_LONG = 8         ; a roller this long (or longer) has the most grip
SLICK_MAX   = 20        ; top speed on ice and rollers, in 1/16 pixel per frame
DEMO_LEVELS = 3         ; the attract AI plays the first this many maps (it knows nothing of the factory parts)

MAX_FALL   = 56         ; further than 7 tiles (56 pixels) kills, unless the landing is a trampoline
BLADE_LEN  = 31         ; tenths of a second in one blade cycle: 2s open, then the wedges close and open again
BLADE_W    = 7          ; tiles in a blade hazard
SPR_H      = 16
START_LIVES = 3
ITEM_POINTS = 10
DOT_POINTS  = 1
CLEAR_BONUS = 100
SPAWN_FRAMES = 48       ; length of the "come to life" animation
COLS         = 40       ; the playfield, in tiles
ROWS         = 24
TP_FRAMES    = 32       ; teleporting: 16 frames of dissolving, then 16 of rebuilding him at the other teleporter
T_MARK       = 127      ; the one unused glyph: the teleport flood fill writes it over the tiles of the group he leaves
MAX_TP_STACK = 64       ; the flood fill's pending tiles (a group is at most 64 tiles: MAX_TELEPORT_GROUP in build_assets.py)
DIE_FRAMES   = 80       ; length of the death animation
CLEAR_FRAMES = 60
TITLE_IDLE_SECS = 10
DEMO_SECS    = 30
OVER_SECS    = 10
SFX_DOT      = 1        ; sndk: the dot's tick-tock, the item's pop, the jump, the scrape (0 is an ordinary one-voice tone)
SFX_ITEM     = 2
SFX_JUMP     = 3
SFX_SLIDE    = 4        ; a sliding platform: a box scraped along a floor
DOT_FRAMES   = 6
ITEM_FRAMES  = 6
JUMP_FRAMES  = 14       ; a short rising boing (the 8-bit spring is about a second; this is the same sweep, quicker)
SLIDE_FRAMES = 16       ; the scrape: 2 frames of shove, a body of 8 that repeats while the platform moves, a 6-frame tail
SLIDE_LOOP   = 2        ; the first frame of the body
SLIDE_TAIL   = 10       ; the first frame of the tail

        .export SCREEN, PM0, M_TITLE, M_PLAY, M_DYING, M_SPAWN, M_CLEAR, M_OVER, M_TELE

; ---------------------------------------------------------------------------
        .segment "ZEROPAGE"
px:       .res 1
py:       .res 1
oldpy:    .res 1
pfloat:   .res 1        ; lines he floated above his box the last time he was drawn (PLAYER_FLOAT +/- the bob)
state:    .res 1
jt:       .res 1        ; index into jump_dy, $FF = not rising
bn:       .res 1        ; a trampoline bounce: frames of full-speed rise (3 pixels) still to go before the usual slowing tail
jumped:   .res 1        ; 1 = this airborne phase began with a jump or a bounce (fire on the ground, or a trampoline)
cx:       .res 1        ; the pixel column of the edge he is on while stepping (see step_to)
hop:      .res 1        ; frames of forced sideways drift left (the hop out of the top of an up chute)
hdir:     .res 1        ; which way that drift goes (the way he faced when the ride ended): 2 = left, else right
rkind:    .res 1        ; which chute he rides: 0 = down (T_SLIDE_R), 1 = up (T_SLIDE_L)
fall:     .res 1        ; pixels fallen since the top of the arc
anim:     .res 1
moved:    .res 1
joy:      .res 1        ; the joystick the game logic sees (hardware, or the AI in attract mode)
joyprev:  .res 1
hjoy:     .res 1        ; the real joystick, always
hprev:    .res 1
tx:       .res 1        ; pixel being queried by get_tile
ty:       .res 1
tmp:      .res 1
tmp2:     .res 1
score:    .res 2
hiscore:  .res 2
left:     .res 1        ; items still to collect
lives:    .res 1
level:    .res 1        ; level number shown on screen, 1..99
lvlidx:   .res 1        ; which map, 0..LEVEL_COUNT-1
mode:     .res 1
demo:     .res 1        ; 1 = attract mode (the AI plays)
demo_n:   .res 1        ; which level the next attract run uses
timer:    .res 2        ; frames left (title idle, attract run, game over)
mtimer:   .res 1        ; frames since the current mode started (saturates at 255)
fps:      .res 1        ; 60 (NTSC) or 50 (PAL)
tr_t:     .res 1        ; the trampoline animation: 0 = none, else 1 + frames since the bounce (2 per step of tramp_amp)
tr_row:   .res 1        ; ... the tile row of the run that is bouncing
tr_l:     .res 1        ; ... its leftmost and rightmost tile columns
tr_r:     .res 1
tr_c:     .res 1        ; ... and the column he landed in (the mat sags deepest there)
tr_a:     .res 1        ; ... the amplitude being drawn
tr_i:     .res 1
frame:    .res 1        ; player sprite frame to draw
drawn:    .res 1        ; how many lines of it to draw (the spawn animation reveals it)
dyi:      .res 1        ; a jump's committed direction until he lands: 1 right, 2 left, 3 straight, 0 not a jump
newhi:    .res 1
deaths:   .res 1        ; counts deaths, for the tests
snd:      .res 1        ; plain-tone timer: its volume, counting down once a frame
sndf:     .res 1        ; ... and its pitch
flash:    .res 1        ; background flash timer
flashc:   .res 1        ; background flash colour
ptr:      .res 2
ptr2:     .res 2
sptr:     .res 2        ; string source
dptr:     .res 2        ; screen destination
dn:       .res 2        ; number being printed
vec:      .res 2        ; mode handler
ai_have:  .res 1        ; AI has a target item
ai_ic:    .res 1        ; ... its tile column
ai_ir:    .res 1        ; ... its tile row
ai_goal:  .res 1        ; pixel x the AI is walking to (the item, or the ladder that leads towards it)
ai_vert:  .res 1        ; JOY_UP / JOY_DOWN to press once aligned with the ladder
a_fp:     .res 1
a_ft:     .res 1
a_pc:     .res 1
a_lc:     .res 1
a_best:   .res 1
a_cost:   .res 1
under:    .res 1        ; map byte under the middle of the feet
vx:       .res 1        ; sliding speed, signed, in 1/16 pixel per frame
vfrac:    .res 1
cfrac:    .res 1        ; belt drift remainder
cacc:     .res 1        ; speed of an accelerating belt
cacc_t:   .res 1
cdir:     .res 1        ; 0 = drifting right, 1 = left
s_acc:    .res 1
s_fric:   .res 1
s_fmask:  .res 1
fcount:   .res 1
gtick:    .res 1        ; frames of play (pegs move every other one)
pg_n:     .res 1        ; pegs in this level
pg_i:     .res 1
pg_k:     .res 1        ; pixels a peg may still shove him this frame
tt_i:     .res 1        ; timed tile scratch
tt_j:     .res 1
tt_c:     .res 1
tt_r:     .res 1
tt_k:     .res 1
tt_f:     .res 1
ov_x:     .res 1
ov_y:     .res 1
tt_o:     .res 1        ; the screen byte (with its end cap) of the tile being armed
tp_t:     .res 1        ; teleporter: frames he has stood on one, 0 = not charging
tp_lock:  .res 1        ; 1 = he has arrived on this one (or it leads nowhere): step off it before it charges again
tp_k:     .res 1        ; the kind (T_TELEPORT or T_TELEPORT_ONCE) of the teleporter he stands on, and the column and row
tp_c:     .res 1        ; ... of the tile of it under his feet
tp_r:     .res 1
tp_dc:    .res 1        ; where it sends him: column and row of the first tile (reading order) of the next teleporter
tp_dr:    .res 1
tp_s4:    .res 1        ; the dissolve: 4 * the step (0 = whole, 16 = gone), index into tp_mask
tp_mr:    .res 1        ; flood fill: the first tile (reading order) found, row and column
tp_mc:    .res 1
tcx:      .res 1        ; flood fill: the tile being looked at
tcy:      .res 1
pk:       .res 1        ; scratch for the masked sprite rows and for counting picture lines while unpacking
sndk:     .res 1        ; 0 = the plain tone on voice 1 (snd/sndf); SFX_DOT, SFX_ITEM, SFX_JUMP or SFX_SLIDE plays a pattern
sndp:     .res 1        ; the frame of that pattern
sndalt:   .res 1        ; which of the two dot tones is in front; it flips each dot
bk:       .res 1        ; bounce height (index into bounce_n) locked for one trampoline row; 0 = none
brow:     .res 1        ; the tile row that lock belongs to. Steering along the row does not retarget it
fbase:    .res 1        ; py of the platform this jump or bounce left. A jump's 7-tile limit is measured from here, not the apex

        .segment "BSS"
tt_col:   .res 8        ; timed tiles (bomb blocks and vanishing blocks that have been stepped on)
tt_row:   .res 8
tt_t:     .res 8        ; frames left in the current phase
tt_ph:    .res 8        ; PH_FUSE, PH_GONE, PH_BOOM, or $FF = free slot
tt_kind:  .res 8
tt_orig:  .res 8        ; the screen byte to put back (it may be an end cap)
pg_x:     .res 2        ; pegs: left edge in pixels
pg_y:     .res 2        ;       top line
pg_min:   .res 2
pg_max:   .res 2
pg_dir:   .res 2        ;       1 = right, $FF = left
pg_wait:  .res 2
pg_kind:  .res 2        ;       0 = white towel, 1 = blue laser peg
lz_t:     .res 2        ;       laser: bit 7 latched after a burst, low 7 bits = frames left in it
lz_arm:   .res 1        ;       1 while a new burst may start (play), 0 to only finish one (death)
cph:      .res 8        ; animation phase of each belt tile
pal0:     .res 24       ; colour of pixel value 1, 2, 3, alt 3 for each row of the screen; the display-list
pal1:     .res 24       ; interrupt copies row n+1's colours into the hardware at the end of row n
pal2:     .res 24
pal3:     .res 24
dli_row:  .res 1        ; the row the next interrupt sets up (1..23)
dli_n:    .res 1        ; interrupts so far (test build only)
ai_kind:  .res 1        ; the AI's target: 0 = item or door, 1 = a dot
a_row:    .res 1
a_k:      .res 1
a_tr:     .res 1
door_open: .res 1       ; 1 once everything is collected: the exit is there to walk into
door_dir: .res 1        ; 1 = fading in, $FF = fading out, 0 = still
door_phase: .res 1      ; how much of the door shows: 0 (none) .. FADE_STEPS (all)
door_tick: .res 1
face:     .res 1        ; which way he looks: 0 at you (until he first moves), 1 right, 2 left
land_t:   .res 1        ; frames of landing squash left
last_st:  .res 1        ; his state on the previous frame (to see a landing)
door_art: .res 48       ; the door as the asset tool drew it (6 tiles of 8 bytes), copied at start
d_i:      .res 1
d_b:      .res 1
d_o:      .res 1
d_p:      .res 1
d_t:      .res 1
tp_a:     .res 1        ; flood fill: the byte that is filled over, and the byte written in its place
tp_b:     .res 1
tp_n:     .res 1        ; flood fill: tiles waiting on the stack (2 bytes each: column, row)
tp_hr:    .res 1        ; the first tile of the group he leaves: row and column
tp_hc:    .res 1

        .segment "SLIDE"            ; $1EE0: sliding platforms of this level (the level tables hold the originals)
sl_n:     .res 1        ; how many (at most 8)
sl_x0:    .res 1        ; px where the current jump or bounce left the ground
sl_c:     .res 8        ; left column, or the only column of a vertical run
sl_r:     .res 8        ; top row
sl_a:     .res 8        ; bit 0-3 length, bit 4-5 direction (0 right, 1 left, 2 down, 3 up), bit 6 row (else column), bit 7 moving

        .segment "BLADES"           ; $1F00: the blade hazards of this level (the level tables hold the rest)
bl_n:     .res 1        ; how many (at most 8)
bl_f:     .res 1        ; frames into the current tenth of a second
bl_h:     .res 1        ; which tenth the first blade is on (0 .. BLADE_LEN-1)
bl_i:     .res 1
bl_a:     .res 1        ; the first blade's delay, while the list is loaded; then a tile being drawn
bl_c:     .res 8        ; left column
bl_r:     .res 8        ; row
bl_o:     .res 8        ; delay after the first blade, in tenths of a second (0, 5, 10 .. 35)
bl_s:     .res 1        ; tenths since the level started, stopping at 36 (past the longest delay)

        .segment "LINKS"            ; $1F20: the buttons and falling parts of this level, and what a button sets off (the link layer)
lk_nb:    .res 1        ; buttons (at most 8)
lk_c:     .res 8        ; left column
lk_r:     .res 8        ; row
lk_l:     .res 8        ; length
lk_g:     .res 8        ; group 0-7
lk_d:     .res 8        ; 1 = down (he is on it, or a falling part rests on it)
lk_nl:    .res 1        ; entries in the link table
lk_p:     .res 2        ; where they are, in the level data: 4 bytes each, type * 16 + group, then a, b, c
lk_sl:    .res 8        ; per sliding platform: nonzero = a button moves it, a jump does not
gv_n:     .res 1        ; falling parts (at most 8)
gv_c:     .res 8        ; left column
gv_r:     .res 8        ; top row (it grows as the part falls)
gv_w:     .res 8        ; width, tiles
gv_h:     .res 8        ; height, tiles
gv_on:    .res 8        ; 1 = falling
lk_i:     .res 1        ; the button or part being handled
lk_e:     .res 1        ; offset of the link entry being handled
lk_gn:    .res 1        ; the group that went down
lk_ty:    .res 1        ; the entry: type, then a, b, c
lk_ta:    .res 1
lk_tb:    .res 1
lk_tc:    .res 1
lk_ti:    .res 1

        .segment "CODE"

; ---------------------------------------------------------------------------
        .macro SETDST addr
        lda #<(addr)
        sta dptr
        lda #>(addr)
        sta dptr+1
        .endmacro

        .macro PUTSTR str, row, col
        lda #<str
        sta sptr
        lda #>str
        sta sptr+1
        SETDST SCREEN + (row) * 40 + (col)
        jsr put_str
        .endmacro

        .macro STR text
        .byte text, $FF
        .endmacro

        .macro BLANK n
        .repeat n
        .byte 0
        .endrepeat
        .byte $FF
        .endmacro

; ---------------------------------------------------------------------------
        .segment "CODE"

start:
        cld
.ifdef DISK
        lda PORTB               ; BASIC off: on an XL/XE its ROM would hide $A000-$BFFF, where the song and the maps are
        ora #$02                ; (the .xex is started with BASIC out, or by the cartridge's own boot code)
        sta PORTB
        lda #1
        sta BASICF              ; ... and stays off after a warm start
.endif
        lda #0
        sta hiscore
        sta hiscore+1
        sta demo_n
        sta deaths
        sta joy
        sta hjoy
        sta hprev
        sta snd
        sta sndk
        sta sndalt
        sta flash
        sta oldpy
        sta frame
        sta demo
        sta tp_s4
        lda #16
        sta drawn
        lda PAL
        and #$0E
        beq @pal
        lda #60
        bne @fps
@pal:   lda #50
@fps:   sta fps

        ldx #47                 ; keep the door's art: its glyphs are rewritten for the fade
@art:   lda DOOR_GLYPHS,x
        sta door_art,x
        dex
        bpl @art
        ldx #7
        lda #0
@cph:   sta cph,x
        dex
        bpl @cph
        sta pg_n
        sta cacc_t
        sta cfrac
        sta vx
        sta vfrac
        sta fcount
        sta gtick
        lda #4
        sta cacc
        jsr clear_pm
        jsr build_dlists        ; the display lists are filled here, not stored
        jsr unpack_splash       ; the title picture is stored packed and expanded to $8000
        lda #<dlist
        sta SDLSTL
        lda #>dlist
        sta SDLSTL+1
        lda #<dli
        sta VDSLST
        lda #>dli
        sta VDSLST+1
        lda #1
        sta dli_row
        ldy #<vbi_hook          ; every vertical blank: the display-list interrupt that goes with the display list
        ldx #>vbi_hook
        lda #7
        jsr SETVBV
        lda #>CHARSET_ADDR
        sta CHBAS
        lda #$11
        sta GPRIOR              ; players in front of the playfield (priority 1); bit 4: the four missiles form a fifth
                                ; player, coloured COLPF3, behind the players and the playfield colours 0-2
        lda #0
        sta SIZEP0
        sta SIZEP0+1            ; the pegs are the same width as the player: one colour clock a pixel
        sta SIZEP0+2
        sta SIZEM               ; the missiles are normal width: 2 clocks each
        lda #>PMAREA
        sta PMBASE
        lda #3
        sta GRACTL              ; enable players and missiles
        jsr enter_title
        lda #$3E                ; DL DMA + single-line PM + missiles + players + normal width
        sta SDMCTL
        lda #$C0                ; vertical blank + display-list interrupts
        sta NMIEN

mainloop:
        jsr vwait
        lda #0
        sta ATRACT
        jsr read_input
        lda demo
        beq @mode
        jsr demo_tick
@mode:  lda mode
        asl a
        tax
        lda mode_tab,x
        sta vec
        lda mode_tab+1,x
        sta vec+1
        jsr run_mode
        jsr animate_belts
        jsr animate_chutes
        jsr update_fx
frame_end:
        jmp mainloop

run_mode:
        jmp (vec)

; Wait for the next frame.
vwait:
        lda RTCLOK+2
@w:     cmp RTCLOK+2
        beq @w
        rts

; ---------------------------------------------------------------------------
; Input: joy bit set = pressed (see JOY_*).
read_input:
        lda hjoy
        sta hprev
        lda STICK0
        eor #$0F
        and #$0F
        sta hjoy
        lda STRIG0
        bne @nofire
        lda hjoy
        ora #JOY_FIRE
        sta hjoy
@nofire:
        rts

; The joystick for the game logic: the real one, or the AI's in attract mode.
get_joy:
        lda joy
        sta joyprev
        lda demo
        bne @ai
        lda hjoy
        sta joy
        rts
@ai:    jmp ai_input

; C set if the real fire button went down this frame.
fire_edge:
        lda hjoy
        and #JOY_FIRE
        beq @no
        lda hprev
        and #JOY_FIRE
        bne @no
        sec
        rts
@no:    clc
        rts

; ---- timers -----------------------------------------------------------------
; timer = A seconds, in frames.
set_timer_secs:
        tax
        lda #0
        sta timer
        sta timer+1
@l:     txa
        beq @d
        lda timer
        clc
        adc fps
        sta timer
        bcc @n
        inc timer+1
@n:     dex
        jmp @l
@d:     rts

; Count the timer down. Z set when it has run out.
tick_timer:
        lda timer
        ora timer+1
        beq @out
        lda timer
        bne @lo
        dec timer+1
@lo:    dec timer
        lda timer
        ora timer+1
@out:   rts

inc_mtimer:
        lda mtimer
        cmp #255
        beq @r
        inc mtimer
@r:     rts

; ---------------------------------------------------------------------------
; Tile lookup. In: tx, ty (pixels). Out: A = tile id, ptr -> its screen byte. A platform end cap comes back
; as the plain tile it is a cap of (tile_canon), so none of the rules below care how a block's ends look.
; Anything outside the playfield (and the score row) counts as brick so the player cannot leave it.
get_tile:
        lda ty
        cmp #192
        bcs @solid
        cmp #8
        bcc @solid
        lda tx
        cmp #160
        bcs @solid
        lsr a
        lsr a
        sta tmp                 ; column
        lda ty
        lsr a
        lsr a
        lsr a
        tax                     ; row
        lda row_lo,x
        clc
        adc tmp
        sta ptr
        lda row_hi,x
        adc #0
        sta ptr+1
        ldy #0
        lda (ptr),y
        tax
        lda tile_canon,x
        rts
@solid: lda #T_BRICK
        rts

; C set if the tile at (tx,ty) is solid (blocks movement). A = the tile.
get_solid:
        jsr get_tile
        tax
        lda tile_flags,x
        and #1
        beq @no
        txa
        sec
        rts
@no:    txa
        clc
        rts

; C set if the tile at (tx,ty) can be stood on: a solid tile, the top edge of a one-way
; platform, or the very top of a ladder.
tile_standable:
        jsr get_tile
        tax
        lda tile_flags,x
        lsr a                   ; bit 0 (solid) -> carry
        bcs @yes
        lsr a                   ; bit 1 (one-way) -> carry
        bcs @top
        cpx #T_LADDER
        bne @no
        lda jumped
        bne @no                 ; a jump passes over a ladder, even the top of one
        lda ty
        and #7
        bne @no                 ; only the top edge of the tile
        lda ty
        sec
        sbc #1
        sta ty
        jsr get_tile            ; tile above must not be ladder
        cmp #T_LADDER
        beq @no
@yes:   sec
        rts
@top:   lda ty
        and #7
        bne @no
        sec
        rts
@no:    clc
        rts

; C set if the player's feet rest on something. A feet line past the last tile row (191 and on; the floor tile
; fills 184-190) is below the playfield: the abyss, so falling off the bottom of the screen is death. (get_tile
; returns brick there, which would otherwise be an invisible floor.)
ground_below:
        lda py
        clc
        adc #SPR_H
        cmp #191
        bcc @on
        clc
        rts
@on:    sta ty
        lda px
        sta tx
        jsr tile_standable
        bcs @done
        lda py
        clc
        adc #SPR_H
        sta ty
        lda px
        clc
        adc #3
        sta tx
        jsr tile_standable
@done:  rts

; C set if a ladder is at the player's body (used to start climbing).
ladder_overlap:
        lda px
        clc
        adc #2
        sta tx
        lda py
        clc
        adc #8
        sta ty
        jsr get_tile
        cmp #T_LADDER
        beq @yes
        lda py
        clc
        adc #15
        sta ty
        jsr get_tile
        cmp #T_LADDER
        beq @yes
        clc
        rts
@yes:   sec
        rts

; C set if a ladder is directly under the feet (climb down from the top).
ladder_under:
        lda px
        clc
        adc #2
        sta tx
        lda py
        clc
        adc #SPR_H
        sta ty
        jsr get_tile
        cmp #T_LADDER
        beq @yes
        clc
        rts
@yes:   sec
        rts

; ---------------------------------------------------------------------------
update_player:
        lda #0
        sta moved
        lda state
        cmp #S_CLIMB
        bne @notclimb
        jmp up_climb
@notclimb:
        cmp #S_AIR
        bne @notair
        jmp up_air
@notair:
        cmp #S_RIDE
        bne @ground
        jmp up_ride

@ground:
        jsr chute_catch         ; walked into a chute: it carries him
        bcc @nochute
        rts
@nochute:
        jsr ground_below
        bcs @standing
        lda #S_AIR              ; walked off an edge
        sta state
        lda #0
        sta jumped              ; walked or was pushed off: not a jump (a trampoline still bounces on the landing)
        sta bk
        sta dyi
        sta fall
        lda py
        sta fbase               ; the ledge he left: the drop is measured from here
        lda #0
        sta vx
        sta vfrac
        sta hop
        lda #$FF
        sta jt
        rts
@standing:
        lda joy
        and #JOY_UP
        beq @noup
        jsr ladder_overlap
        bcc @noup
        jmp start_climb
@noup:  lda joy
        and #JOY_DOWN
        beq @nodown
        jsr ladder_under
        bcc @nodown
        jmp start_climb
@nodown:
        lda joy
        and #JOY_FIRE
        beq @surface
        lda joyprev
        and #JOY_FIRE
        bne @surface            ; need a fresh press
        lda #0
        sta jt
        sta fall
        sta vx
        sta vfrac
        sta hop
        lda joy                 ; the direction held now is the whole jump; neither means straight up
        and #JOY_RIGHT
        beq @nright
        lda #1
        bne @setd
@nright:
        lda joy
        and #JOY_LEFT
        beq @straight
        lda #2
        bne @setd
@straight:
        lda #3
@setd:  sta dyi
        cmp #3
        bcs @nof
        sta face                ; 1 and 2 are the same values face uses
@nof:           lda py
        sta fbase               ; the platform he jumped from: the 7 tiles start here, not at the apex
        lda px
        sta sl_x0               ; so a platform he jumps off does not slide away under him
        inc jumped              ; (0 on the ground)
        lda #S_AIR
        sta state
        jsr sfx_jump            ; the leap; walking off a ledge stays silent
        jmp do_horiz
@surface:
        jsr surface_drift       ; belts carry you; sets `under`
        lda under
        ldx #0
        cmp #T_ICE
        beq @slick
        inx
        cmp #T_ROLLER
        beq @slick
        lda #0
        sta vx
        sta vfrac
        jmp do_horiz
@slick: jmp slick_move

; ---- chutes ------------------------------------------------------------------------------
; Chutes are vertical, one tile wide, and neither solid nor a surface: nothing stands on them and in the air he passes
; straight through. Only WALKING (the ground state) into one catches him. A DOWN chute catches him from under
; his feet (py+16: a chute that fills a gap in the floor). At his body rows alone it stands on the floor he walks on
; and has nowhere to take him, so he walks through it. An UP chute does not grab him as he walks: it is a walk along
; the platform unless he is holding up while he is on the chute tile (his body rows, or the tile under his feet), and
; only then does it carry him. He is then locked in (S_RIDE, joystick ignored) and carried to the end of the column,
; 2 pixels a frame. C set (and the ride begun) if he walked into one.
chute_catch:
        lda joy
        and #JOY_UP
        beq @feet               ; not holding up: an up chute is just part of the walk
        lda px
        clc
        adc #2
        sta tx
        lda py
        clc
        adc #8
        sta ty
        jsr get_tile
        cmp #T_SLIDE_L
        beq @got
        lda py
        clc
        adc #15
        sta ty
        jsr get_tile
        cmp #T_SLIDE_L
        beq @got
@feet:  lda px
        clc
        adc #2
        sta tx
        lda py
        clc
        adc #SPR_H
        sta ty
        jsr get_tile
        cmp #T_SLIDE_R
        beq @got                ; a down chute under his feet always carries him
        cmp #T_SLIDE_L
        bne @no
        lda joy
        and #JOY_UP
        beq @no                 ; an up chute under his feet: only when he presses up
@got:   ldx #0                  ; A = the tile: down (T_SLIDE_R) or up. (UP path left A = T_SLIDE_L)
        cmp #T_SLIDE_R
        beq @kind
        inx
@kind:  stx rkind
        lda px
        clc
        adc #2
        and #$FC                ; snap to the tile column
        sta px
        lda py
        and #$FE                ; (even, so 2 pixel steps meet a tile edge exactly)
        sta py
        lda #S_RIDE
        sta state
        lda #$FF
        sta jt
        lda #0
        sta fall
        sta vx
        sta vfrac
        sta hop
        sta jumped
        sta bk                  ; a chute ride is not part of the bounce
        sta dyi
        sec
        rts
@no:    clc
        rts

; One frame of the ride. Down: while a chute is directly under the feet, py += 2. He cannot step off, jump out or be
; steered out; the ride ends only when there is no chute under his feet (he is below the last tile). The fall that
; follows starts there, so the chute itself is safe and only a drop of more than 7 tiles after its end kills him.
; Up: while a chute is at the feet row, py -= 2; when his feet are above the top tile he hops out in the direction he
; faces (a short jump with a few pixels of forced drift) to land on the platform beside the top.
up_ride:
        lda px
        clc
        adc #2
        and #$FC
        sta px                  ; (a peg might have nudged him)
        sta tx
        lda rkind
        bne @up
        lda py
        clc
        adc #SPR_H
        sta ty
        jsr get_tile
        cmp #T_SLIDE_R
        bne @free
        inc py
        inc py
        rts
@up:    lda py
        cmp #10
        bcc @hop                ; (do not go up into the score row)
        clc
        adc #15
        sta ty
        jsr get_tile
        cmp #T_SLIDE_L
        bne @hop
        dec py
        dec py
        rts
@hop:   lda face                ; (he does not turn while riding: the joystick is ignored)
        sta hdir
        lda #HOP_JT
        sta jt
        lda #HOP_FRAMES
        sta hop
        bne @air                ; (always)
@free:  lda #$FF
        sta jt
        lda #0
        sta hop                 ; the drop starts here: more than 7 tiles after the chute still kills
@air:   lda #S_AIR
        sta state
        lda py
        sta fbase
        lda #0
        sta fall
        sta vx
        sta vfrac
        rts

; ---- what the surface under the feet does ---------------------------------------------------
; Belts drift the player (in 1/16 pixel per frame: slow 8, normal 16, fast 32; an
; accelerating belt starts at 4 and gains 1 every 4 frames up to 32). Sets `under`.
surface_drift:
        ldx #0                  ; probe under the middle of the feet, then under each foot: a belt
@probe: stx tt_j                ; may be under only one of them
        lda px
        clc
        adc probe_dx,x
        sta tx
        lda py
        clc
        adc #SPR_H
        sta ty
        jsr get_tile
        ldx tt_j
        bne @n0
        sta tt_k                ; remember the middle tile
@n0:    sta under
        jsr is_surface
        bcs @found
        ldx tt_j
        inx
        cpx #3
        bcc @probe
        lda tt_k
        sta under
@found: lda under
        sec
        sbc #T_CONV_FIRST
        cmp #8
        bcs @none               ; (anything below the belt ids wraps round to a big number)
        tax
        lda conv_dir,x
        sta cdir
        lda conv_spd,x
        bne @fixed
        inc cacc_t              ; accelerating belt
        lda cacc_t
        and #3
        bne @gotacc
        lda cacc
        cmp #32
        bcs @gotacc
        inc cacc
@gotacc:
        lda cacc
        jmp @belt
@fixed: pha
        lda #4
        sta cacc
        lda #0
        sta cacc_t
        pla
@belt:  sta tmp                 ; walking with the belt: carried at its full speed on top of his own. Walking
        lda joy                 ; against it: it pulls at him only 3/8 as hard, so he can always walk onto
        ldx cdir                ; it and along it, just slowly
        bne @bl
        and #JOY_LEFT           ; the belt carries right: left is against it
        jmp @bt
@bl:    and #JOY_RIGHT
@bt:    beq @full               ; not walking against it
        lda tmp
        lsr a
        lsr a
        pha                     ; speed/4 + speed/8
        lsr a
        sta tmp
        pla
        clc
        adc tmp
        jmp @drift
@full:  lda tmp
        jmp @drift
@none:  lda #4
        sta cacc
        lda #0
        sta cacc_t
        sta cfrac
        rts
@drift: clc
        adc cfrac
        sta cfrac
@loop:  lda cfrac
        cmp #16
        bcc @done
        sec
        sbc #16
        sta cfrac
        lda cdir
        bne @left
        jsr push_right
        jmp @loop
@left:  jsr push_left
        jmp @loop
@done:  rts

; C set if tile A does something to a player standing on it: a belt, ice or roller.
is_surface:
        cmp #T_ICE
        beq @y
        cmp #T_ROLLER
        beq @y
        sec
        sbc #T_CONV_FIRST
        cmp #8
        bcc @y
        clc
        rts
@y:     sec
        rts

; Move one pixel with all the usual collision, without the walking animation.
push_right:
        lda moved
        pha
        lda anim
        pha
        jsr move_right
        pla
        sta anim
        pla
        sta moved
        rts

push_left:
        lda moved
        pha
        lda anim
        pha
        jsr move_left
        pla
        sta anim
        pla
        sta moved
        rts

; Ice and rollers (X = 0 ice, 1 roller): speed up gradually, glide when you let go.
slick_move:
        lda slick_fric,x
        sta s_fric
        lda slick_fmask,x
        sta s_fmask
        lda slick_acc,x
        cpx #1
        bne @gotacc
        jsr roller_len          ; a roller grips harder the longer it is
@gotacc:
        sta s_acc
        inc fcount
        lda joy
        and #JOY_RIGHT
        beq @noright
        lda vx
        clc
        adc s_acc
        bmi @setr               ; still moving left
        cmp #SLICK_MAX+1
        bcc @setr
        lda #SLICK_MAX
@setr:  sta vx
        jmp @move
@noright:
        lda joy
        and #JOY_LEFT
        beq @coast
        lda vx
        sec
        sbc s_acc
        bpl @setl               ; still moving right
        cmp #256-SLICK_MAX
        bcs @setl
        lda #256-SLICK_MAX
@setl:  sta vx
        jmp @move
@coast: lda fcount              ; no input: friction, on some frames
        and s_fmask
        bne @move
        lda vx
        beq @move
        bmi @cneg
        sec
        sbc s_fric
        bpl @setc
        lda #0
        beq @setc
@cneg:  clc
        adc s_fric
        bmi @setc
        lda #0
@setc:  sta vx
@move:  lda vx
        bne @go
        rts
@go:    bmi @mneg
        clc
        adc vfrac
        sta vfrac
@r:     lda vfrac
        cmp #16
        bcc @rts
        sbc #16
        sta vfrac
        lda px
        pha
        jsr move_right
        pla
        cmp px
        bne @r
        beq @stop
@mneg:  eor #$FF
        clc
        adc #1                  ; |vx|
        clc
        adc vfrac
        sta vfrac
@l:     lda vfrac
        cmp #16
        bcc @rts
        sbc #16
        sta vfrac
        lda px
        pha
        jsr move_left
        pla
        cmp px
        bne @l
@stop:  lda #0
        sta vx
        sta vfrac
@rts:   rts

; How many roller tiles are in this run under the feet (1..ROLLER_LONG): the longer the roller, the faster it
; picks the player up (acceleration = its length in 1/16 pixel per frame per frame).
roller_len:
        lda #0
        sta tt_i                ; (get_tile clobbers X, so the probe index lives here)
@base:  ldx tt_i                ; the roller tile under the feet (middle, then each foot), as a pixel column
        lda px
        clc
        adc probe_dx,x
        and #$FC
        sta tt_c
        jsr @probe
        beq @found
        inc tt_i
        lda tt_i
        cmp #3
        bcc @base
@found: lda #1
        sta tt_k
        lda tt_c
        sta tt_j
@l:     lda tt_j
        sec
        sbc #4
        bcc @r0
        jsr @probe
        bne @r0
        inc tt_k
        lda tt_k
        cmp #ROLLER_LONG
        bcc @l
        rts
@r0:    lda tt_c
        sta tt_j
@r:     lda tt_j
        clc
        adc #4
        jsr @probe
        bne @done
        inc tt_k
        lda tt_k
        cmp #ROLLER_LONG
        bcc @r
@done:  lda tt_k
        rts
@probe: sta tt_j                ; A = pixel column: Z set if there is a roller under it
        sta tx
        lda py
        clc
        adc #SPR_H
        sta ty
        jsr get_tile
        cmp #T_ROLLER
        rts

; Snap onto the ladder column and start climbing.
start_climb:
        lda px
        clc
        adc #2
        and #$FC
        sta px
        lda #S_CLIMB
        sta state
        lda #$FF
        sta jt
        lda #0
        sta fall
        sta hop
        sta bn
        sta jumped
        sta bk
        rts

; ---- airborne ---------------------------------------------------------------
up_air:
        lda jumped
        bne @noladder           ; a jump, including a bounce, is not pulled onto a ladder
        lda dyi
        bne @noladder           ; nor is a committed direction
        lda joy
        and #JOY_UP
        beq @noladder
        jsr ladder_overlap
        bcc @noladder
        jmp start_climb         ; grab a ladder mid-air
@noladder:
        lda hop
        beq @free
        dec hop                 ; the hop out of an up chute: drift the way he faces, joystick ignored
        lda hdir
        cmp #2
        bne @hr
        jsr move_left
        jmp @drift
@hr:    jsr move_right
        jmp @drift
@free:  jsr do_horiz
@drift: lda jt
        cmp #$FF
        beq air_fall

        lda bn
        beq @table
        dec bn                  ; a trampoline bounce: bn frames at full speed first (jt stays where it is: the
        dec jt                  ; inc below undoes this), then the usual slowing tail of the jump
        lda #3
        bne @have               ; (always)
@table: ldx jt                  ; rising: jump_dy[jt] pixels this frame. Nothing above him matters while he rises:
        lda jump_dy,x           ; no head bumps, he just overlays blocks, bombs, platforms and chutes (only the
        beq @apex               ; score row is a ceiling)
@have:  sta tmp2
@rise:  lda py
        cmp #9
        bcc @apex
        dec py
        dec tmp2
        bne @rise
        inc jt
        rts
@apex:  lda #$FF
        sta jt
        lda #0
        sta bn
        rts

; Falling: slower than rising, so he floats down. The pixels a frame depend on how far he has fallen (`fall` counts
; pixels; more than 7 tiles of them kills, unless he lands on a trampoline): 1 for the first FALL_SLOW, then the pattern 1, 1, 2 (fall bit 1 clear = 2) up to
; FALL_FAST, then 2. Pixels are moved one at a time. He lands on the first surface under his feet, but never inside a
; solid: if a solid is at the row just above the feet (he rose into a block and is coming back down through it) he keeps
; falling until he is clear.
air_fall:
        lda fall
        cmp #FALL_FAST
        bcs @two
        cmp #FALL_SLOW
        bcc @one
        and #2
        bne @one
@two:   lda #2
        bne @speed
@one:   lda #1
@speed: sta tmp2
@step:  jsr ground_below
        bcc @fall
        jsr feet_clear
        bcs @land
@fall:  inc py
        lda py
        cmp #240                ; fallen out of sight: death (the death animation's own fall stops at 200)
        bcs @abyss
        inc fall
        dec tmp2
        bne @step
        rts
@land:  jsr try_bounce          ; a trampoline bounces him, however far he fell and whether or not he jumped
        bcs @bounced            ; nothing above bounces too: he keeps going until he lands somewhere else
        lda jumped
        beq @drop               ; walked off or was dropped: `fall` is the whole drop, from the ledge
        lda py
        sec
        sbc fbase               ; a jump: the 7 tiles start at the platform he left, not at the apex
        bcc @safe               ; he landed above that platform
        cmp #MAX_FALL+1
        bcc @safe
        bcs @fatal              ; (always)
@drop:  lda fall
        cmp #MAX_FALL+1         ; more than 7 tiles is death on anything else
        bcc @safe
@fatal: jsr through_blades      ; A = the drop; unless he fell through a blade hazard on the way
        bcs @safe
        jmp die
@safe:  lda #S_GROUND
        sta state
        lda #0
        sta fall
        sta jumped
        sta bk                  ; left the mat: the next bounce chooses its height again
        sta dyi
        sta vfrac               ; the sideways jump's step counter
@bounced:
        rts
@abyss: jmp die

; Landing on a trampoline (any fall, jumped or not; the tile under the middle of his feet, else under either foot, like
; belts): he is thrown straight up to a surface he can land on. Looking up row by row (BOUNCE_ROWS at most, never above
; BOUNCE_TOP), the probes are the middle (px+2) and either foot (px, px+3). The target is the nearest surface at least
; 2 tiles up in those columns: a one-tile stub (a pad or a post sitting just above the mat) does not hide the platform
; above it, which is what made one tile of a run go dead while the tiles beside it launched. If his own columns have
; no such landing, the same search runs BOUNCE_NEAR tiles to either side, so a ceiling that stops a tile or two short
; of where he landed still throws him and he can steer onto it. Only when nothing that tall is in reach does a one-tile
; surface count. The bounce is the end of an ordinary jump (BOUNCE_JT: the last 17 pixels of jump_dy) after
; bounce_n[k] extra frames of 3 pixels, so it rises 17 + 3*bounce_n[k] pixels >= 8*k + 8. Nothing in range: he still
; bounces, at the height of an ordinary jump (BOUNCE_OPEN), and every landing on the mat bounces again until he lands
; somewhere else. That height is chosen once for the trampoline row he is on (`bk`, `brow`): steering to either
; side, under a higher or a lower platform, does not change it. A trampoline on another row chooses again, and so does
; the next bounce after he has landed off this one. Walking across it never comes through here. Not a trampoline:
; C clear and A = 0.
; C set (the bounce begun, state still S_AIR) if he bounced.
try_bounce:
        lda py
        clc
        adc #SPR_H
        sta ty
        jsr bounce_find
        bcs @tramp
        lda ty                  ; a pad sitting on the mat: his feet are on it, the trampoline is the tile below
        clc
        adc #8
        sta ty
        jsr bounce_find
        bcs @below
        lda #0                  ; not a trampoline
        clc
        rts
@below: jsr bounce_mark
        jmp @from
@tramp: jsr bounce_mark
@from:  lda bk                  ; still on the row this bounce started on: keep that height
        beq @seek
        lda brow
        cmp tt_r
        bne @seek
        lda bk
        jmp @go
@seek:  lda py
        clc
        adc #SPR_H
        and #$F8
        sta tt_c                ; the top of the tile he landed on (the mat, or the pad on it)
        lda #0
        sta tt_i                ; nearest surface in his own columns (0 = none), k = 1 included
        sta tt_o                ; nearest surface there that is at least 2 tiles up
        sta tmp2                ; the same, BOUNCE_NEAR tiles to either side
        lda #1
        sta tt_k
@up:    lda tt_c
        sec
        sbc #8
        sta tt_c
        cmp #BOUNCE_TOP
        bcc @choose
        jsr bounce_own
        bcc @side
        lda tt_i
        bne @tall
        lda tt_k
        sta tt_i
@tall:  lda tt_k
        cmp #2
        bcc @side
        sta tt_o                ; the next real landing in his column: stop, a higher one must not steal it
        bne @choose
@side:  lda tt_k
        cmp #2
        bcc @next
        lda tmp2
        bne @next
        jsr bounce_side
        bcc @next
        lda tt_k
        sta tmp2
@next:  inc tt_k
        lda tt_k
        cmp #BOUNCE_ROWS+1
        bcc @up
@choose:
        lda tt_o
        bne @go
        lda tmp2
        bne @go
        lda tt_i
        bne @go
        lda #BOUNCE_OPEN        ; nothing above: bounce at jump height, and the next landing on the mat bounces too
@go:    tax
        stx bk
        lda tt_r
        sta brow
        lda bounce_n,x
        sta bn
        lda #BOUNCE_JT
        sta jt
        lda #0
        sta fall
        lda #1
        sta jumped              ; a bounce counts as a jump, so the next trampoline bounces too
        lda py
        sta fbase               ; the mat he bounced from: the next 7 tiles start here, not at the apex
        lda px
        sta sl_x0
        lda dyi
        and #$7F                ; a sideways jump remembers its direction through the straight drop (bit 7)
        cmp #1
        beq @keepd
        cmp #2
        beq @keepd
        lda #0                  ; a straight jump, or a fall: the stick still works, so he can leave the mat
        sta dyi
        sta vfrac
        beq @sent
@keepd: sta dyi                 ; the bounce keeps that direction. Holding the other way does not turn him around
@sent:  jsr tramp_start
        jsr sfx_jump            ; the same leap as a jump
        sec
        rts

; C set if one of the foot probes at (tx from px, ty already set) is a trampoline. tx is that pixel.
bounce_find:
        ldx #0
@p:     stx tt_j
        lda px
        clc
        adc probe_dx,x
        sta tx
        jsr get_tile
        cmp #T_TRAMPOLINE
        beq @yes
        ldx tt_j
        inx
        cpx #3
        bcc @p
        clc
        rts
@yes:   sec
        rts

; tx, ty is a trampoline tile: remember its column and row for the rubber-band animation.
bounce_mark:
        lda tx
        lsr a
        lsr a
        sta tt_f
        lda ty
        lsr a
        lsr a
        lsr a
        sta tt_r
        rts

; C set if a surface is at this row (tt_c) under the middle of his feet or either foot.
bounce_own:
        ldx #0
@p:     stx tt_j
        lda px
        clc
        adc probe_dx,x
        sta tx
        lda tt_c
        sta ty
        jsr tile_standable
        bcs @yes
        ldx tt_j
        inx
        cpx #3
        bcc @p
        clc
@yes:   rts

; C set if a surface is at this row within BOUNCE_NEAR tiles to either side of his feet. A pixel that
; would wrap past the screen is not probed: get_tile would call it brick, a phantom wall.
bounce_side:
        ldx #1
@d:     stx tt_j
        jsr bounce_left
        bcs @yes
        ldx tt_j
        jsr bounce_right
        bcs @yes
        ldx tt_j
        inx
        cpx #BOUNCE_NEAR+1
        bcc @d
        clc
@yes:   rts

; X = tiles to the left of his left foot. C set if that tile is a surface on this row.
bounce_left:
        txa
        asl a
        asl a
        sta tmp
        lda px
        sec
        sbc tmp
        bcc @no
        sta tx
        lda tt_c
        sta ty
        jmp tile_standable
@no:    clc
        rts

; X = tiles to the right of his right foot.
bounce_right:
        txa
        asl a
        asl a
        sta tmp
        lda px
        clc
        adc #3
        bcs @no
        adc tmp
        bcs @no
        cmp #160
        bcs @no
        sta tx
        lda tt_c
        sta ty
        jmp tile_standable
@no:    clc
        rts

; C set if neither foot column has a solid tile at the lowest row of the body (py+15). (At the bottom of the screen
; the floor is the edge itself.)
feet_clear:
        lda py
        cmp #176
        bcs @clear
        clc
        adc #15
        sta ty
        lda px
        sta tx
        jsr get_solid
        bcs @no
        lda px
        clc
        adc #3
        sta tx
        jsr get_solid
        bcs @no
@clear: sec
        rts
@no:    clc
        rts

; ---- climbing ---------------------------------------------------------------
up_climb:
        lda joy
        and #(JOY_LEFT | JOY_RIGHT)
        beq @vert
        jsr ground_below
        bcc @vert               ; nothing to step onto: keep holding the ladder
        lda #S_GROUND
        sta state
        jmp do_horiz
@vert:  lda joy
        and #JOY_UP
        beq @down
        lda px
        sta tx
        lda py
        sec
        sbc #1
        sta ty
        jsr get_solid
        bcs @done               ; ceiling
        lda py
        clc
        adc #15
        sta ty
        jsr get_tile
        cmp #T_LADDER
        bne @leave
        dec py
        inc anim
        inc moved
        lda py
        clc
        adc #15
        sta ty
        jsr get_tile
        cmp #T_LADDER
        beq @done
@leave: lda #S_GROUND           ; stepped off the top of the ladder
        sta state
        rts
@down:  lda joy
        and #JOY_DOWN
        beq @done
        lda px
        sta tx
        lda py
        clc
        adc #SPR_H
        sta ty
        jsr get_solid
        bcs @floor
        inc py
        inc anim
        inc moved
        lda py
        clc
        adc #15
        sta ty
        jsr get_tile
        cmp #T_LADDER
        beq @done
@floor: lda #S_GROUND           ; reached a floor, or the ladder ended
        sta state
@done:  rts

; ---- walking ----------------------------------------------------------------
do_horiz:
        lda dyi                 ; a jump keeps the direction it left with (3: straight up, no steering)
        beq @joy
        and #$7F                ; bit 7, if a bounce still carries it, is the same left or right
        cmp #1
        beq @side
        cmp #2
        bne @rts
@side:  lda vfrac               ; 13 pixels across 20 frames, one hold at a time, so the arc stays smooth
        clc
        adc #13
        cmp #20
        bcc @hold
        sbc #20                 ; carry is set
        sta vfrac
        lda dyi
        and #$7F
        cmp #1
        beq @right
        jmp move_left
@hold:  sta vfrac
        rts
@joy:   lda joy
        and #JOY_RIGHT
        beq @left
@right: jmp move_right
@left:  lda joy
        and #JOY_LEFT
        beq @rts
        jmp move_left
@rts:   rts

; One step right or left if nothing solid is in the way at the head, the middle or the feet. (Stairs and chutes are
; not solid: you walk through them, and jump up onto them.)
move_right:
        lda px
        cmp #156
        bcs @blk
        clc
        adc #4                  ; right edge after the step
        sta tx
        jmp step_to
@blk:   rts

move_left:
        lda px
        beq @blk
        sec
        sbc #1
        sta tx
        jmp step_to
@blk:   rts

; Walk into pixel column tx (px moves by one: the caller has put the new edge in tx) unless blocked: a solid tile
; at the head, middle or feet row of that column blocks him, unless he is already inside a solid at that row on
; the edge he is on now (he rose into a block: he slides about in it and out of it, rather than being stuck).
step_to:
        lda tx
        cmp px
        bcc @lft
        sbc #1                  ; (carry set) moving right: the edge he is on is one pixel behind the new one
        bcs @cx
@lft:   adc #1                  ; moving left: one pixel on
@cx:    sta cx
        lda py
        jsr step_row
        bcs @blk
        lda py
        clc
        adc #8
        jsr step_row
        bcs @blk
        lda py
        clc
        adc #15
        jsr step_row
        bcs @blk
        lda tx                  ; moving right: the new edge is past px; left: it is before it
        cmp px
        bcc @left
        inc px
        jmp @moved
@left:  dec px
@moved: inc anim
        inc moved
@blk:   rts

; C set if stepping into column tx is blocked at pixel row A: a solid there, unless he is inside a solid already
; at that row on the edge he is on (cx). tx is kept.
step_row:
        sta ty
        jsr get_solid
        bcc @free
        lda tx
        pha
        lda cx
        sta tx
        jsr get_solid
        pla
        sta tx
        bcc @blocked
@free:  clc
        rts
@blocked:
        sec
        rts

; ---------------------------------------------------------------------------
; Pick up items and check for spikes.
check_tiles:
        ldx #0
@next:  lda px
        clc
        adc pt_dx,x
        sta tx
        lda py
        clc
        adc pt_dy,x
        sta ty
        stx tmp2
        jsr get_tile
        cmp #T_ITEM
        beq @item
        cmp #T_DOOR_BL          ; any of the door's six tiles ...
        bcc @skip
        cmp #T_DOOR_TR+1
        bcs @skip
        lda door_open           ; ... once it is there
        beq @skip
        jmp level_clear
@item:  lda tmp2                ; an item is only collected AT HIS LEVEL: only the feet points (the last two, py+13: the
        cmp #4                  ; row his feet are in) collect it, never the head or mid-body ones, and neither does
        bcc @skip               ; rising (the up phase of a jump or hop, or a ride up a chute): he is passing through
        lda state               ; it from below. Standing, walking, climbing, riding down and falling collect it.
        cmp #S_AIR
        bne @notair
        lda jt
        cmp #$FF
        bne @skip               ; rising in a jump
        beq @take
@notair:
        cmp #S_RIDE
        bne @take
        lda rkind
        bne @skip               ; carried up a chute
@take:  lda #T_EMPTY
        ldy #0
        sta (ptr),y             ; remove it from the screen
        jsr pickup
@skip:  ldx tmp2
        inx
        cpx #6
        bne @next

        lda py                  ; spikes: only the part of the tile from its tips down hurts (SPIKE_TOP)
        clc
        adc #15
        sta ty
        and #7
        cmp #SPIKE_TOP
        bcc @safe
        lda px
        sta tx
        jsr get_tile
        cmp #T_SPIKE
        bne @right
        jmp die
@right: lda px
        clc
        adc #3
        sta tx
        jsr get_tile
        cmp #T_SPIKE
        bne @safe
        jmp die
@safe:  jsr blade_hit          ; a blade tile at his body: the two have closed on him
        bcc @noblade
        jmp die
@noblade:
        rts

; An item is picked up (it is already off the screen).
pickup:
        jsr sfx_item
        lda #ITEM_POINTS
        jmp collected

; A dot is eaten.
pickup_dot:
        jsr sfx_dot
        lda #DOT_POINTS
collected:
        jsr add_score
        dec left
        bne @rts
        jsr open_doors          ; that was the last one: the exit opens
        lda #$20
        sta sndf
        lda #14
        jsr sfx_note            ; the door's tone replaces the dot or the item that opened it
        lda #$A8                ; cyan flash
        sta flashc
        lda #12
        sta flash
@rts:   rts

; Walking into the open door finishes the level.
level_clear:
        lda #CLEAR_BONUS
        jsr add_score
        lda #M_CLEAR
        sta mode
        lda #0
        sta mtimer
        sta drawn               ; he has gone through the door ...
        lda #$FF
        sta door_dir            ; ... which fades away behind him
        lda #FR_STAND
        sta frame
        rts

; Everything is collected: the exit door fades in.
open_doors:
        lda #1
        sta door_open
        sta door_dir
        rts

; The door's six glyphs are redrawn from door_art with only the pixels whose fade step (door_thr) is below
; door_phase: phase 0 shows nothing, FADE_STEPS shows all of it.
door_draw:
        ldx #47
@byte:  stx d_i
        lda door_art,x
        sta d_b
        lda #0
        sta d_o
        sta d_p
@pix:   asl d_o
        asl d_o
        lda d_i                 ; threshold index = 4 * byte + pixel
        asl a
        asl a
        clc
        adc d_p
        tay
        lda d_b
        and #$C0
        sta d_t                 ; the pixel, in bits 7-6
        jsr door_step           ; the fade step of this pixel (door_thr holds two per byte)
        cmp door_phase
        bcs @hidden             ; not yet its turn
        lda d_t
        asl a                   ; bits 7-6 down to 1-0
        rol a
        rol a
        ora d_o
        sta d_o
@hidden:
        asl d_b
        asl d_b
        inc d_p
        lda d_p
        cmp #4
        bne @pix
        ldx d_i
        lda d_o
        sta DOOR_GLYPHS,x
        dex
        bpl @byte
        rts

; Every other frame the door takes one step towards fully there (door_dir = 1) or gone ($FF).
door_fade:
        lda door_dir
        beq @rts
        inc door_tick
        lda door_tick
        and #1
        bne @rts
        lda door_phase
        clc
        adc door_dir
        sta door_phase
        ldx #0
        cmp #FADE_STEPS
        beq @end
        cmp #0
        bne @draw
@end:   stx door_dir
@draw:  jmp door_draw
@rts:   rts

; Standing on a platform tile with a dot in it eats the dot (either foot counts).
eat_dots:
        lda state
        bne eat_end             ; only when standing
        lda px
        sta tx
        lda py
        clc
        adc #SPR_H
        sta ty
        jsr eat_at
        lda px
        clc
        adc #3
        sta tx
        lda py
        clc
        adc #SPR_H
        sta ty
eat_at: lda ty
        cmp #192
        bcs eat_end             ; off the bottom of the screen
        jsr get_tile            ; X = the byte on the screen, ptr -> its cell
        lda tile_flags,x
        and #F_DOT
        beq eat_end
        lda tile_canon,x        ; the plain tile stays behind
        ldy #0
        sta (ptr),y
        jmp pickup_dot
eat_end: rts

; A points onto the 16-bit score (stops at 65535).
add_score:
        clc
        adc score
        sta score
        bcc @r
        inc score+1
        bne @r
        lda #$FF
        sta score
        sta score+1
@r:     rts

die:
        lda mode
        cmp #M_PLAY
        bne @rts                ; already dying (or the level is done)
        lda #M_DYING
        sta mode
        lda #0
        sta mtimer
        sta dyi
        sta moved
        sta sndk                ; cut off a dot or an item; the pop starts next frame
        lda #16
        sta drawn
        lda #FR_DIE_A
        sta frame
        inc deaths
@rts:   rts

; ---------------------------------------------------------------------------
; Mode handlers: one call per frame.
mode_play:
        jsr blade_anim          ; the picture he is about to walk into
        jsr door_fade
        jsr get_joy
        jsr update_slides           ; before he moves, so a platform he is about to land on can leave
        jsr update_player
        lda mode
        cmp #M_PLAY
        bne @draw
        jsr check_tiles
        lda mode
        cmp #M_PLAY
        bne @draw
        jsr arm_under           ; bomb blocks and vanishing blocks under the feet
        jsr eat_dots
        jsr update_buttons      ; a button he stands on (or a part rests on) sets its group off
        jsr update_gravity      ; the parts they let go of fall
        jsr update_timed
        jsr tramp_anim
        jsr update_pegs
        lda mode
        cmp #M_PLAY
        bne @draw
        jsr tp_update           ; a second on a teleporter sends him away
        lda mode
        cmp #M_PLAY
        bne @draw
        jsr choose_frame
@draw:  jsr draw_player
        jmp draw_hud

; Death: he pops in place (the two pop frames), then we respawn or end the game. He does not hop or fall.
mode_dying:
        clc
        jsr laser_tick          ; a bolt already in flight finishes its fifth of a second
        jsr inc_mtimer
        lda #0                  ; the pop replaces a dot or an item that was still sounding
        sta sndk
        lda mtimer              ; the two pop frames, and his colour flickers
        lsr a
        lsr a
        and #1
        clc
        adc #FR_DIE_A
        sta frame
        lda mtimer
        and #2
        beq @c1
        lda #$44
        bne @c2
@c1:    lda #PAL_PLAYER
@c2:    sta PCOLR0
        lda mtimer              ; a short pop
        cmp #18
        bcs @quiet
        lda #5
        sta snd
        lda mtimer
        asl a
        clc
        adc #30
        sta sndf
@quiet: jsr draw_player
        jsr draw_hud
        lda mtimer
        cmp #DIE_FRAMES
        bcc @r
        jmp death_done
@r:     rts

death_done:
        lda demo
        bne @again              ; the demo never runs out of lives
        dec lives
        beq @over
@again: jmp begin_level         ; same map, items restored; the score is kept
@over:  jmp enter_gameover

; Come to life: the player is drawn line by line from the top, then blinks, in changing colours.
mode_spawn:
        lda hjoy                ; keep joy current so a held button is not a fresh press later
        sta joy
        jsr inc_mtimer
        lda #0
        sta sndk
        lda mtimer
        cmp #SPAWN_FRAMES/3*2
        bcs @blink
        lsr a
        clc
        adc #1
        sta drawn               ; 1..16 lines
        jmp @col
@blink: lda #16
        sta drawn
        lda mtimer
        and #2
        beq @col
        lda #0
        sta drawn               ; off for two frames, on for two
@col:   lda mtimer
        asl a
        asl a
        asl a
        and #$F0
        ora #$0E
        sta PCOLR0              ; cycling hue
        lda #4
        sta snd
        lda mtimer              ; rising pitch
        asl a
        clc
        adc mtimer
        sta tmp
        lda #190
        sec
        sbc tmp
        sta sndf
        lda #FR_STAND
        sta frame
        jsr draw_player
        jsr draw_hud
        lda mtimer
        cmp #SPAWN_FRAMES
        bcc @rts
        lda #M_PLAY
        sta mode
        lda #16
        sta drawn
        lda #PAL_PLAYER
        sta PCOLR0
@rts:   rts

; Teleporting: he dissolves for 16 frames, is moved to the next teleporter (the one-use pad he leaves is spent now) at the 17th
; and is rebuilt there over the last 16. The joystick is ignored and nothing acts on him (pegs and fuses stand still, as
; in the spawn). tp_s4 is the step of the dissolve for draw_player: 1..16 going, 16 down to 1 coming back.
mode_tele:
        lda hjoy                ; keep joy current so a held button is not a fresh press later
        sta joy
        jsr inc_mtimer
        lda #0
        sta sndk
        lda mtimer
        cmp #TP_FRAMES/2+1
        bne @nomove
        jsr tp_move
@nomove:
        lda mtimer
        cmp #TP_FRAMES/2+1
        bcs @in
        asl a                   ; going: the step is the frame number
        asl a
        bne @set                ; (never 0)
@in:    lda #TP_FRAMES+1        ; coming back: 16 down to 1
        sec
        sbc mtimer
        asl a
        asl a
@set:   sta tp_s4
        lda #160                ; a sweep up and down
        sec
        sbc tp_s4
        sta sndf
        lda #3
        sta snd
        jsr draw_player
        jsr draw_hud
        lda mtimer
        cmp #TP_FRAMES
        bcc @rts
        lda #M_PLAY
        sta mode
        lda #0
        sta tp_s4
        lda #1
        sta tp_lock             ; he stands on a teleporter: step off before it charges again
@rts:   rts

; Level cleared: a rising arpeggio while a bubble bath wipes the screen, then on to the next level.
mode_clear:
        jsr inc_mtimer
        lda #0
        sta sndk
        jsr door_fade
        lda mtimer
        lsr a
        lsr a
        and #3
        tax
        lda clear_notes,x
        sta sndf
        lda #4
        sta snd
        jsr bath_wipe
        jsr draw_player
        jsr draw_hud
        lda mtimer
        cmp #CLEAR_FRAMES
        bcc @r
        lda level
        cmp #99
        bcs @nolevel
        inc level
@nolevel:
        inc lvlidx
        lda lvlidx
        ldx demo
        cmp wrap_tab,x          ; a demo stays on the maps the AI can play
        bcc @go
        lda #0
        sta lvlidx
@go:    jmp begin_level
@r:     rts

; The change of level is a bubble bath, not a colour flash. Glyph 127 is a soap bubble (a bright glint, a hollow
; middle), and every other frame one more playfield row turns into bubbles. The score row is left alone. The
; bubble scrolls up so the suds move. The next level is drawn over them when this mode ends.
bath_wipe:
        lda mtimer
        cmp #1
        bne @rows               ; the first frame plants the bubble in the character set
        ldx #7
@art:   lda bubble,x
        sta CHARSET_ADDR + 127 * 8,x
        dex
        bpl @art
@rows:  lda mtimer
        lsr a
        beq @spin               ; 0 is the score row
        cmp #24
        bcs @spin
        tax
        lda row_lo,x
        sta ptr
        lda row_hi,x
        sta ptr+1
        ldy #39
        lda #127
@cell:  sta (ptr),y
        dey
        bpl @cell
@spin:  lda mtimer
        and #3
        bne @rts
        lda CHARSET_ADDR + 127 * 8
        sta tmp
        ldx #0
@up:    lda CHARSET_ADDR + 127 * 8 + 1,x
        sta CHARSET_ADDR + 127 * 8,x
        inx
        cpx #7
        bcc @up
        lda tmp
        sta CHARSET_ADDR + 127 * 8 + 7
@rts:   rts

mode_title:
        jsr RMT_PLAY
        lda RTCLOK+2
        and #$20
        beq @off
        PUTSTR str_press, SPLASH_TEXT, 10
        jmp @chk
@off:   PUTSTR str_blank19, SPLASH_TEXT, 10
@chk:   jsr fire_edge
        bcc @t
        jmp new_game
@t:     jsr tick_timer
        bne @rts
        jmp enter_attract
@rts:   rts

; Silence the title song. Its pointers live in a_best..tt_j, which gameplay uses for other
; things, so those are cleared too. The player's own stop routine puts POKEY back to the
; plain 64 kHz channels the sound effects expect.
        .assert a_best = $CB, error, "the title song's pointers must stay at $CB"
        .assert tt_j = $DD, error, "the title song's pointers must stay through $DD"
tune_off:
        jsr RMT_STOP
        ldx #(tt_j - a_best)
        lda #0
@c:     sta a_best,x
        dex
        bpl @c
        rts

mode_over:
        jsr inc_mtimer
        lda mtimer
        cmp #60
        bcc @tick               ; the screen is not skippable for a second
        lda RTCLOK+2
        and #$20
        beq @off
        PUTSTR str_press2, 18, 15
        jmp @chk
@off:   PUTSTR str_blank10, 18, 15
@chk:   jsr fire_edge
        bcc @tick
        jmp enter_title
@tick:  jsr tick_timer
        bne @rts
        jmp enter_title
@rts:   rts

; Attract mode: fire starts a real game, the timer returns to the title.
demo_tick:
        jsr fire_edge
        bcc @t
        jmp new_game
@t:     jsr tick_timer
        bne @rts
        jmp enter_title
@rts:   rts

; ---------------------------------------------------------------------------
; Mode changes.
enter_title:
        lda #M_TITLE
        sta mode
        lda #0
        sta demo
        sta mtimer
        sta flash
        sta snd
        sta sndk                ; the title song has the whole POKEY from here
        lda #0                  ; song line 0
        ldx #<RMT_MODULE
        ldy #>RMT_MODULE
        jsr RMT_INIT
        jsr hide_player
        ; The picture's colours (shadow registers) and the title's display list are both taken over by the next vertical
        ; blank, together, and so is the display-list interrupt that goes with it (vbi_hook): the swap is clean. The text
        ; rows are written after it (they show the old screen for a moment, under the new picture).
        jsr splash_shadow
        jsr set_dl_title
        jsr vwait
        jsr splash_text_colors
        jsr draw_title
        lda hiscore
        sta dn
        lda hiscore+1
        sta dn+1
        SETDST SCREEN + (SPLASH_TEXT + 1) * 40 + 22
        ldx #5
        jsr put_dec
        lda #TITLE_IDLE_SECS
        jmp set_timer_secs

enter_attract:
        lda #1
        sta demo
        lda #0
        sta score
        sta score+1
        lda demo_n
        sta lvlidx
        clc
        adc #1
        sta level
.ifdef DISK
        cmp wrap_tab+1          ; (a disk may have fewer maps than that)
.else
        cmp #DEMO_LEVELS
.endif
        bcc @s
        lda #0
@s:     sta demo_n              ; (level - 1) is demo_n before this call; next run uses the next map
        lda #START_LIVES
        sta lives
        lda #DEMO_SECS
        jsr set_timer_secs
        jmp begin_level

new_game:
        lda #0
        sta demo
        sta score
        sta score+1
        sta lvlidx
        lda #1
        sta level
.ifdef START_MAP                ; `task run-map -- N`: a game that starts on map N (for trying maps out)
        lda #START_MAP-1
        sta lvlidx
        lda #START_MAP
        sta level
.endif
        lda #START_LIVES
        sta lives
        jmp begin_level

enter_gameover:
        lda #M_OVER
        sta mode
        lda #0
        sta mtimer
        sta newhi
        sta flash
        jsr hide_player
        lda score+1             ; new hi-score?
        cmp hiscore+1
        bcc @nohi
        bne @hi
        lda score
        cmp hiscore
        bcc @nohi
        beq @nohi
@hi:    lda score
        sta hiscore
        lda score+1
        sta hiscore+1
        lda #1
        sta newhi
@nohi:  jsr draw_gameover
        jsr game_colors         ; the rainbow of the playfield, a hue a row
        lda #$4A
        sta pal3 + 7            ; red "game over" (the heading's row)
        lda score
        sta dn
        lda score+1
        sta dn+1
        SETDST SCREEN + 10 * 40 + 22
        ldx #5
        jsr put_dec
        lda hiscore
        sta dn
        lda hiscore+1
        sta dn+1
        SETDST SCREEN + 12 * 40 + 22
        ldx #5
        jsr put_dec
        lda newhi
        beq @s
        PUTSTR str_newhi, 15, 12
@s:     lda #$B0
        sta sndf
        lda #14
        jsr sfx_note
        lda #OVER_SECS
        jmp set_timer_secs

; Load the map for lvlidx, put the player at its start and play the "come to life" animation.
begin_level:
        jsr tune_off            ; leaving the title (a new game, or the demo) lets the tune go
.ifdef CART
        jsr fetch_level         ; the level's data comes out of its ROM bank into LEVEL_BUF
.endif
        ldx lvlidx
        lda level_lo,x
        sta ptr
        lda level_hi,x
        sta ptr+1
        jsr copy_map
        jsr hud_labels
        jsr clear_pm
        jsr timed_reset
        jsr load_pegs
        jsr load_slides
        jsr load_links
        jsr load_blades
        jsr blade_draw
        lda #0
        sta vx
        sta vfrac
        sta cfrac
        sta fcount
        sta gtick
        sta cacc_t
        lda #4
        sta cacc
        ldx lvlidx
        lda level_sx,x
        sta px
        lda level_sy,x
        sta py
        lda level_items,x
        sta left
        lda #S_GROUND
        sta state
        lda #$FF
        sta jt
        lda #0
        sta fall
        sta hop
        sta bn
        sta jumped
        sta bk
        sta dyi
        sta hdir
        sta rkind
        sta anim
        sta moved
        sta mtimer
        sta ai_have
        sta flash
        sta door_open           ; no door yet: it appears when everything is collected
        sta door_dir
        sta door_phase
        sta door_tick
        sta face                ; looking at you, not squashed
        sta land_t
        sta last_st
        sta tp_t                ; no teleporter charging, none to step off first, not dissolving
        sta tp_lock
        sta tp_s4
        jsr door_draw
        lda #FR_STAND
        sta frame
        lda #0
        sta drawn
        lda #M_SPAWN
        sta mode
        jsr draw_hud            ; the numbers are right from the first frame
        jsr set_dl_play         ; (from the title this is the change of display list: it happens at the next vertical blank)
        jmp game_colors

.ifdef CART
; The cartridge. ROM is 16 banks of 8 KB, one of which shows at a time at $A000-$BFFF; writing to $D500+bank picks it
; (Atarimax 128 KB cartridge: the type that flash carts and emulators know best). Bank 1, the home bank, holds the title
; picture and song and stays selected except while a level is being copied. See tools/mkcart.py for what is in each bank.
CARTBANK   = $D500
BANK_HOME  = 1
LEVEL_BUF  = $0700              ; where the level being played is (the 6 KB at $0700 are free RAM without DOS)
        .export LEVEL_BUF, level_bank, level_src_lo, level_src_hi, level_len_lo, level_len_hi, fetch_level   ; for tests/test_cart.py

; Copy the data of level lvlidx from its bank into LEVEL_BUF and put the home bank back.
fetch_level:
        ldx lvlidx
        lda level_src_lo,x
        sta ptr
        lda level_src_hi,x
        sta ptr+1
        lda #<LEVEL_BUF
        sta ptr2
        lda #>LEVEL_BUF
        sta ptr2+1
        lda level_len_lo,x
        sta tmp
        lda level_len_hi,x
        sta tmp2
        ldy level_bank,x
        sta CARTBANK,y
        ldy #0
@page:  lda tmp2
        beq @tail
@pb:    lda (ptr),y
        sta (ptr2),y
        iny
        bne @pb
        inc ptr+1
        inc ptr2+1
        dec tmp2
        jmp @page
@tail:  lda tmp
        beq @done
@tb:    lda (ptr),y
        sta (ptr2),y
        iny
        cpy tmp
        bne @tb
@done:  ldy #BANK_HOME
        sta CARTBANK,y
        rts
.endif

; Expand the zero-run map at ptr into the 960-byte screen. A 0 is followed by the number of zeros to write
; (1-255); any other byte is one tile. Stops after exactly 960 bytes, which is the whole playfield.
copy_map:
        lda #<SCREEN
        sta ptr2
        lda #>SCREEN
        sta ptr2+1
        lda #$C0
        sta tmp                 ; 960 bytes still to write
        lda #$03
        sta tmp2
@next:  ldy #0
        lda (ptr),y
        jsr adv_ptr
        cmp #0
        beq @run
        jsr map_put
        jmp @next
@run:   ldy #0
        lda (ptr),y
        jsr adv_ptr
        tax
@zero:  lda #0
        jsr map_put
        dex
        bne @zero
        jmp @next

adv_ptr:
        inc ptr
        bne @ok
        inc ptr+1
@ok:    rts

; Write A to the screen and count it. The 960th byte returns from copy_map itself.
map_put:
        ldy #0
        sta (ptr2),y
        inc ptr2
        bne @p
        inc ptr2+1
@p:     lda tmp
        bne @d
        dec tmp2
@d:     dec tmp
        lda tmp
        ora tmp2
        beq @last
        rts
@last:  pla
        pla
        rts

; The fade step (0-15) of door pixel Y. door_thr stores two of them per byte, the even index in the low nibble.
door_step:
        tya
        lsr a
        tay
        lda door_thr,y
        bcc @lo
        lsr a
        lsr a
        lsr a
        lsr a
@lo:    and #$0F
        rts

; Blank the 1 KB screen.
clear_screen:
        lda #<SCREEN
        sta ptr2
        lda #>SCREEN
        sta ptr2+1
        ldx #4
        lda #0
@page:  ldy #0
@b:     sta (ptr2),y
        iny
        bne @b
        inc ptr2+1
        dex
        bne @page
        rts

; The title's text rows. The picture covers rows 0-21, so only HI-SCORE (row 23) is stored, and the digits are
; written just after this by enter_title. Row 22 is the blinking PRESS FIRE.
draw_title:
        jsr clear_screen
        PUTSTR str_hiscore, 23, 13
        rts

; The game-over card. Bubbles do not die, they pop: platform tiles are scattered round the edge like pixels, thick at the
; screen's edge and thinning out five tiles in (a different scatter every time, from POKEY's random numbers), with the middle
; left open; the playfield's rainbow (game_colors: a hue a row, starting where this level's would) paints them. A BOOM
; either side of the heading; the labels are written over the rest, the score digits, the hi-score digits and NEW HIGH SCORE
; by enter_gameover.
RANDOM  = $D20A
draw_gameover:
        jsr clear_screen
        lda #0
        sta ty                  ; row
@row:   ldx ty
        lda row_lo,x
        sta ptr
        lda row_hi,x
        sta ptr+1
        stx tmp                 ; rows from the top edge ...
        lda #23
        sec
        sbc ty                  ; ... and from the bottom: the nearer one
        cmp tmp
        bcs @v
        sta tmp
@v:     ldy #0                  ; column
@col:   sty tmp2
        tya
        cmp #20
        bcc @h
        lda #39
        sec
        sbc tmp2                ; columns from the right edge
@h:     cmp tmp
        bcc @d
        lda tmp                 ; a = how many tiles from the nearest edge
@d:     cmp #4
        bcs @next               ; the open middle
        tax
        lda RANDOM
        cmp go_dust,x
        bcs @next
        lda #T_PLATFORM
        sta (ptr),y
@next:  iny
        cpy #40
        bne @col
        inc ty
        lda ty
        cmp #24
        bne @row
        lda #T_BOOM
        sta SCREEN + 7 * 40 + 11
        sta SCREEN + 7 * 40 + 27
        PUTSTR str_over, 7, 15
        PUTSTR str_score, 10, 13
        PUTSTR str_hiscore, 12, 13
        rts

; Fill the two display lists. They are the same bytes the ROM used to hold: 24 blank lines, then the picture or
; the playfield, then a jump back to the top.
build_dlists:
        jsr build_play_dl
        jmp build_title_dl

build_play_dl:
        lda #$70
        sta dlist
        sta dlist+1
        sta dlist+2
        lda #$C4
        sta dlist+3
        lda #<SCREEN
        sta dlist+4
        lda #>SCREEN
        sta dlist+5
        ldx #21
        lda #$84
@m:     sta dlist+6,x
        dex
        bpl @m
        lda #$04
        sta dlist+28
        lda #$41
        sta dlist+29
        lda #<dlist
        sta dlist+30
        lda #>dlist
        sta dlist+31
        rts

build_title_dl:
        lda #<dlist_title
        sta ptr2
        lda #>dlist_title
        sta ptr2+1
        lda #$70
        jsr dl_emit
        jsr dl_emit
        jsr dl_emit
        lda #$4E
        jsr dl_emit
        lda #<splash
        jsr dl_emit
        lda #>splash
        jsr dl_emit
        ldx #SPLASH_SPLIT-1
        lda #$0E
        jsr dl_emit_x
        lda #$4E
        jsr dl_emit
        lda #<splash_b
        jsr dl_emit
        lda #>splash_b
        jsr dl_emit
        ldx #CREDIT_AT - SPLASH_SPLIT - 2
        lda #$0E
        jsr dl_emit_x
        lda #$8E                ; the last line of the picture: the display-list interrupt for the text rows' colours
        jsr dl_emit
        lda #$44
        jsr dl_emit
        lda #<(SCREEN + SPLASH_TEXT * 40)
        jsr dl_emit
        lda #>(SCREEN + SPLASH_TEXT * 40)
        jsr dl_emit
        lda #$04
        jsr dl_emit
        lda #$4E                ; and under the text, the bottom of the bitmap: the credit (tools/credit.py)
        jsr dl_emit
        lda #<(splash_b + (CREDIT_AT - SPLASH_SPLIT) * 40)
        jsr dl_emit
        lda #>(splash_b + (CREDIT_AT - SPLASH_SPLIT) * 40)
        jsr dl_emit
        ldx #CREDIT_LINES - 1
        lda #$0E
        jsr dl_emit_x
        lda #$41
        jsr dl_emit
        lda #<dlist_title
        jsr dl_emit
        lda #>dlist_title
        jmp dl_emit

dl_emit_x:
        jsr dl_emit
        dex
        bne dl_emit_x
        rts

dl_emit:
        ldy #0
        sta (ptr2),y
        inc ptr2
        bne @e
        inc ptr2+1
@e:     rts

; Expand splash_pack over the picture RAM. Each row is five groups of eight bytes: a flag byte (bit 0 is the
; leftmost; set = the next source byte, clear = the byte in the row above) and then just those source bytes.
; Line SPLASH_SPLIT is written at splash_b, the next 4 KB boundary, and the 16 bytes in between stay zero.
unpack_splash:
        lda #<splash_pack
        sta ptr
        lda #>splash_pack
        sta ptr+1
        lda #<splash
        sta ptr2
        lda #>splash
        sta ptr2+1
        lda #0
        sta sptr
        sta sptr+1
        sta pk
@line:  lda pk
        cmp #SPLASH_SPLIT
        bne @go
        lda #<splash_b
        sta ptr2
        lda #>splash_b
        sta ptr2+1
@go:    lda ptr2
        pha
        lda ptr2+1
        pha
        ldx #5                  ; 40 bytes a line, eight at a time
@grp:   ldy #0
        lda (ptr),y
        jsr adv_ptr
        sta tmp
        lda #8
        sta tmp2
@bit:   lsr tmp
        bcc @copy
        ldy #0
        lda (ptr),y
        jsr adv_ptr
        jmp @put
@copy:  lda sptr+1
        beq @nil
        ldy #0
        lda (sptr),y
        jmp @put
@nil:   lda #0
@put:   ldy #0
        sta (ptr2),y
        inc ptr2
        bne @d1
        inc ptr2+1
@d1:    inc sptr
        bne @d2
        inc sptr+1
@d2:    dec tmp2
        bne @bit
        dex
        bne @grp
        pla
        sta sptr+1
        pla
        sta sptr
        inc pk
        lda pk
        cmp #SPLASH_LINES
        bne @line
        rts

; The play screen's colours: the score row has its own, every other row gets a hue from pal_hues (stepping
; along the list from row to row, offset by the level) plus grey, white and ice blue.
game_colors:
        lda #PAL_HUD
        sta COLOR0              ; the score row
        lda #PAL_GREY
        sta COLOR1
        lda #PAL_WHITE
        sta COLOR2
        lda #PAL_ICE
        sta COLOR3
        lda #PAL_BG
        sta COLOR4
        ldx #1
@row:   txa
        clc
        adc lvlidx
        and #7
        tay
        lda pal_hues,y
        sta pal0,x
        lda #PAL_GREY
        sta pal1,x
        lda #PAL_WHITE
        sta pal2,x
        lda #PAL_ICE
        sta pal3,x
        inx
        cpx #24
        bne @row
        lda #PAL_PLAYER
        sta PCOLR0              ; pink bubble
        lda #PAL_EYES
        sta PCOLR3              ; white eyes
        lda #$0E
        sta PCOLR1              ; white towels
        sta PCOLR2
        ldx pg_n
        beq @pegc
        dex
@pegc1: lda pg_kind,x
        beq @pegw
        lda #PEG_BLUE
        sta PCOLR1,x
@pegw:  dex
        bpl @pegc1
@pegc:  rts

; ---- the title's picture -------------------------------------------------------------------------------------------
; The title uses its own display list (dlist_title): SPLASH_LINES single-line rows of mode E for the picture
; (the pixel values 0-3 are COLBK, COLPF0, COLPF1, COLPF2) and then the two text rows of mode 4. The picture takes its
; colours from the shadow registers; one display-list interrupt on the last line of the picture gives the text rows their
; own colours (pal0-3, row SPLASH_TEXT: navy letters over the picture's pink).

; The picture's colours go into the shadow registers (they reach the hardware at the next vertical blank).
splash_shadow:
        lda #PAL_SPLASH_LIGHT
        sta COLOR0
        lda #PAL_SPLASH_NAVY
        sta COLOR1
        lda #PAL_SPLASH_WHITE
        sta COLOR2
        lda #PAL_SPLASH_NAVY
        sta COLOR3
        lda #PAL_SPLASH_BG
        sta COLOR4
        rts

; The text rows' colours: every row of pal0-3 holds the same set (the title is not banded).
splash_text_colors:
        ldx #23
@l:     lda #PAL_SPLASH_LIGHT
        sta pal0,x
        lda #PAL_SPLASH_NAVY
        sta pal1,x
        sta pal2,x
        lda #PAL_SPLASH_WHITE
        sta pal3,x
        dex
        bpl @l
        rts

; Which display list the screen uses from the next vertical blank on (the OS copies SDLSTL then, and vbi_hook picks the
; matching interrupt routine in the same blank). Both lists are in the one page of the DLIST segment.
set_dl_title:
        lda #>dlist_title
        sta SDLSTL+1
        lda #<dlist_title
        sta SDLSTL
        rts

set_dl_play:
        lda #>dlist
        sta SDLSTL+1
        lda #<dlist
        sta SDLSTL
        rts

; Deferred vertical-blank routine: the display-list interrupt routine and its row counter must match the display list
; that the OS has just made current (no interrupt can happen in the blank, so the change is atomic).
vbi_hook:
        lda SDLSTL
        cmp #<dlist_title
        beq @title
        lda #<dli
        sta VDSLST
        lda #>dli
        sta VDSLST+1
        lda #1
        sta dli_row             ; the game's interrupts start at row 1 every frame
        jmp XITVBV
@title: lda #<dli_title
        sta VDSLST
        lda #>dli_title
        sta VDSLST+1
        jmp XITVBV

; The title's only display-list interrupt, on the last line of the picture: the text rows' colours.
dli_title:
        pha
        txa
        pha
        tya
        pha
.ifdef TEST
        inc dli_n
.endif
        lda pal0 + SPLASH_TEXT
        ldx pal1 + SPLASH_TEXT
        ldy pal2 + SPLASH_TEXT
        sta WSYNC
        sta COLPF0
        stx COLPF1
        sty COLPF2
        lda pal3 + SPLASH_TEXT
        sta COLPF3
        pla
        tay
        pla
        tax
        pla
        rti

; Display-list interrupt: runs at the last line of a row; sets the colours of the next one.
dli:
        pha
        txa
        pha
        tya
        pha
.ifdef TEST
        inc dli_n
.endif
        ldx dli_row
        lda pal3,x
        cmp #LASER_RED          ; this row has a bolt: colour 3 is red for its third scan line only
        beq @beam
        lda pal0,x
        ldy pal1,x
        sta WSYNC
        sta COLPF0
        sty COLPF1
        lda pal2,x
        sta COLPF2
        lda pal3,x
        sta COLPF3
        jmp @adv
@beam:  lda pal0,x
        ldy pal1,x
        sta WSYNC               ; scan line 0 of the row
        sta COLPF0
        sty COLPF1
        lda pal2,x
        sta COLPF2
        lda #PAL_ICE
        sta COLPF3
        sta WSYNC               ; scan line 1
        sta WSYNC               ; scan line 2, the third pixel row of the peg
        lda #LASER_RED
        sta COLPF3
        sta WSYNC               ; scan line 3
        lda #PAL_ICE
        sta COLPF3
@adv:   inx
        cpx #24
        bcc @keep
        ldx #1                  ; the row after the last: the next frame starts again at row 1
@keep:  stx dli_row
        pla
        tay
        pla
        tax
        pla
        rti

; Zero the player/missile RAM.
clear_pm:
        lda #<PMAREA
        sta ptr
        lda #>PMAREA
        sta ptr+1
        ldx #8
        ldy #0
        lda #0
@l:     sta (ptr),y
        iny
        bne @l
        inc ptr+1
        dex
        bne @l
        rts

hide_player:
        jsr clear_pm
        lda #0
        sta HPOSP0
        sta HPOSP3
        sta HPOSM0
        sta HPOSM0+1
        sta HPOSM0+2
        sta HPOSM0+3
        sta HPOSP1
        sta HPOSP1+1
        sta oldpy
        sta pg_n
        rts

; ---------------------------------------------------------------------------
; Which sprite frame matches what the player is doing.
choose_frame:
        lda state               ; (locked in a chute he does not turn, whatever the joystick says)
        cmp #S_RIDE
        beq @face
        lda dyi                 ; a jump keeps the face it left with
        bne @face
        lda joy                 ; he looks the way he last tried to go
        and #JOY_RIGHT
        beq @nr
        lda #1
        sta face
        bne @face
@nr:    lda joy
        and #JOY_LEFT
        beq @face
        lda #2
        sta face
@face:  lda last_st             ; landing: squash for a few frames
        cmp #S_AIR
        bne @nl
        lda state
        bne @nl                 ; (still in the air, or on a ladder)
        lda #LAND_FRAMES
        sta land_t
@nl:    lda state
        sta last_st
        cmp #S_CLIMB
        beq @climb
        cmp #S_AIR
        beq @air
        cmp #S_RIDE
        beq @ride
        lda land_t              ; on the ground
        beq @walk
        dec land_t
        lda #FR_SQUASH
        bne @fam                ; (always)
@walk:  lda moved
        beq @stand
        lda anim                ; walking: lean one way, then look that way, every 4 pixels
        and #4
        beq @stand
        lda #FR_LEAN
        ldx face
        cpx #2
        bne @set
        lda #FR_LEAN+1
@set:   sta frame
        rts
@stand: lda #FR_STAND
@fam:   clc
        adc face
        sta frame
        rts
@air:   lda #0
        sta land_t
        lda jt                  ; the first frames of a jump: squashed, then stretched out
        cmp #3
        bcs @stretch
        lda #FR_SQUASH
        bne @fam
@stretch:
        lda #FR_STRETCH
        bne @fam
@ride:  lda #0                  ; riding a chute: standing, looking the way he last went
        sta land_t
        lda #FR_STAND
        jmp @fam
@climb: lda #0
        sta land_t
        lda moved               ; wobbling up the ladder
        beq @c0
        lda anim
        lsr a
        lsr a
        and #1
        clc
        adc #FR_LEAN            ; lean right / lean left
        sta frame
        rts
@c0:    lda #FR_STAND
        sta frame
        rts

; Draw the player sprite: erase the old image, copy the first `drawn` lines of `frame`, position it. He is three
; layers: the body (Player 0), the eyes (Player 3) and the third colour (the four missiles, each 2 clocks wide, side by
; side at HPOS, +2, +4 and +6; the missile page holds 2 bits per missile per line, see spr_third). The image starts
; pfloat (1 to 3, PLAYER_FLOAT +/- the bob) lines above the top of the physics box (py), i.e. at PM byte py - pfloat +
; PM_YOFF. If py is less than pfloat (he is above the screen, as in the death hop) the subtraction wraps to 253..255 and, like any
; value of 200 or more, hides him: nothing is drawn, nothing is written above or below the 256 bytes of a player.
draw_player:
        ldx oldpy
        ldy #SPR_H
        lda #0
@erase: sta PM0Y,x
        sta PM3Y,x
        sta MISSY,x
        inx
        dey
        bne @erase
        lda px
        clc
        adc #46                 ; left edge of the playfield is colour clock 48; he is 8 wide on a 4 wide box
        sta HPOSP0
        sta HPOSP3
        sta HPOSM0
        clc
        adc #2
        sta HPOSM0+1
        adc #2
        sta HPOSM0+2
        adc #2
        sta HPOSM0+3
        lda RTCLOK+2            ; the bubble drifts up and down: 1 to 3 lines above his box, a period of 64 frames
        and #63
        tax
        jsr bob_at
        sta pfloat
        lda py
        sec
        sbc pfloat              ; he floats above his box
        cmp #200
        bcc @on
        lda #200                ; off the screen (above or below): nothing to draw, and next time nothing to erase
@on:    sta oldpy
        cmp #200
        bcs @rts
        ldx frame
        lda spr_lo,x
        sta ptr
        lda spr_hi,x
        sta ptr+1
        ldx oldpy
        ldy #0
@body:  cpy drawn
        bcs @eyes
        lda (ptr),y
        sta PM0Y,x
        inx
        iny
        cpy #SPR_H
        bne @body
@eyes:  ldx frame                  ; the eyes and the third colour are stored as a mask plus the lines that have pixels
        lda spr_elo,x
        sta sptr
        lda spr_ehi,x
        sta sptr+1
        lda #<PM3Y
        sta mask_put+1
        lda #>PM3Y
        sta mask_put+2
        jsr draw_mask
        ldx frame
        lda spr_tlo,x
        sta sptr
        lda spr_thi,x
        sta sptr+1
        lda #<MISSY
        sta mask_put+1
        lda #>MISSY
        sta mask_put+2
        jsr draw_mask
        lda tp_s4
        bne tp_mask_player      ; teleporting: dissolve what was drawn
@rts:   rts

; Draw one masked sprite (eyes or missiles) at oldpy. sptr points at a 16-bit mask, low byte first, bit 0 of it the
; top row, then the bytes of the rows whose bit is set. mask_put is the sta absolute,x the caller points at the page.
; The code runs from RAM, so patching those two address bytes is the one copy of this loop serving both pages.
draw_mask:
        ldy #0
        lda (sptr),y
        sta tmp
        iny
        lda (sptr),y
        sta tmp2
        iny
        ldx #0
dm_row: cpx drawn
        bcs dm_rts
        lsr tmp2
        ror tmp
        bcc dm_zero
        lda (sptr),y
        iny
        bne dm_put
dm_zero:
        lda #0
dm_put: pha
        stx pk
        txa
        clc
        adc oldpy
        tax
        pla
mask_put:
        sta a:$0000,x           ; absolute,x (forced): the caller overwrites the two address bytes
        ldx pk
        inx
        cpx #SPR_H
        bne dm_row
dm_rts: rts

; X = frame 0..63. A = how many lines he floats above his box: 2, then 3, then 2, then 1, then 2.
; BOB_3, BOB_2, BOB_1 and BOB_BACK are the frames where it changes. The editor's BOB_FLOAT is the same series.
bob_at:
        lda #2
        cpx #BOB_3
        bcc @done
        lda #3
        cpx #BOB_2
        bcc @done
        lda #2
        cpx #BOB_1
        bcc @done
        lda #1
        cpx #BOB_BACK
        bcc @done
        lda #2
@done:  rts

; AND the 16 lines just drawn with the dissolve step's mask (tp_mask, see build_assets.py): a row's byte is the mask
; of the body and the eyes, and rotated left by two bits it is the mask of the missiles (their bits are laid out in
; pairs the other way round, see third_cells).
tp_mask_player:
        ldx oldpy               ; (he is on the screen: draw_player got here)
        lda #0
        sta tmp
@m:     lda tmp
        and #3
        ora tp_s4
        tay
        lda tp_mask,y
        sta tmp2
        and PM0Y,x
        sta PM0Y,x
        lda tmp2
        and PM3Y,x
        sta PM3Y,x
        lda tmp2
        asl a
        adc #0
        asl a
        adc #0
        and MISSY,x
        sta MISSY,x
        inx
        inc tmp
        lda tmp
        cmp #SPR_H
        bne @m
        rts

; ---------------------------------------------------------------------------
; Text and numbers.

; Copy the $FF-terminated string at sptr to the screen at dptr.
put_str:
        ldy #0
@l:     lda (sptr),y
        cmp #$FF
        beq @d
        sta (dptr),y
        iny
        bne @l
@d:     rts

; Print dn (16 bit) as X decimal digits (1-5) at dptr.
put_dec:
        stx tmp2
        lda #5
        sec
        sbc tmp2
        tax                     ; first power of ten
        ldy #0
@digit: lda #0
        sta tmp
@sub:   lda dn
        sec
        sbc pow_lo,x
        pha
        lda dn+1
        sbc pow_hi,x
        bcc @done               ; went below zero: this digit is finished
        sta dn+1
        pla
        sta dn
        inc tmp
        bne @sub
@done:  pla
        lda tmp
        clc
        adc #T_DIGIT0
        sta (dptr),y
        iny
        inx
        cpx #5
        bne @digit
        rts

; The fixed words of the score row. (Called after the level is copied, which overwrites row 0.)
hud_labels:
        PUTSTR str_score, 0, 0
        PUTSTR str_level, 0, 12
        lda demo
        bne @demo
        PUTSTR str_lives, 0, 22
        jmp @left
@demo:  PUTSTR str_demo, 0, 22
@left:  PUTSTR str_left, 0, 31
        rts

; The numbers of the score row, every frame.
draw_hud:
        lda score
        sta dn
        lda score+1
        sta dn+1
        SETDST SCREEN + 6
        ldx #5
        jsr put_dec
        lda level
        sta dn
        lda #0
        sta dn+1
        SETDST SCREEN + 18
        ldx #2
        jsr put_dec
        lda demo
        bne @demo
        lda lives
        sta dn
        lda #0
        sta dn+1
        SETDST SCREEN + 28
        ldx #1
        jsr put_dec
        jmp @left
@demo:  lda RTCLOK+2            ; blink DEMO
        and #$20
        beq @show
        PUTSTR str_blank5, 0, 22
        jmp @left
@show:  PUTSTR str_demo, 0, 22
@left:  lda left
        sta dn
        lda #0
        sta dn+1
        SETDST SCREEN + 36
        ldx #3
        jmp put_dec

; A plain tone on voice 1. A is how many frames it lasts (and its volume, which falls by one a frame);
; the pitch is already in sndf. A dot or item pattern that is still playing is cut off.
sfx_note:
        sta snd
        lda #0
        sta sndk
        rts

; The next dot. The two tones take turns in front; the other details are in sfx_dot_play.
sfx_dot:
        lda sndalt
        eor #1
        sta sndalt
        lda #SFX_DOT
        bne sfx_begin           ; (always)

; An item: the bubble pop in item_fx.
sfx_item:
        lda #SFX_ITEM
        bne sfx_begin           ; (always)

; A jump: the rising leap in jump_fx.
sfx_jump:
        lda #SFX_JUMP
sfx_begin:
        sta sndk
        lda #0
        sta sndp
        sta snd                 ; the pattern owns the voices; a plain tone must not also play
        rts

; A sliding platform took a step: a box pushed across a floor. It starts when nothing else is sounding, and its
; body repeats for as long as the platform keeps stepping; once it stops the tail runs out. A dot, an item or a jump
; takes over the voices, and the scrape comes back on the next step. X (the slider) is kept.
sfx_scrape:
        lda sndk
        cmp #SFX_SLIDE
        beq @on
        ora snd                 ; free only when no pattern and no plain tone is sounding
        bne @rts
        lda #SFX_SLIDE
        jmp sfx_begin
@on:    lda sndp
        cmp #SLIDE_TAIL
        bcc @rts
        lda #SLIDE_LOOP         ; the tail has begun but the platform is still moving: back into the body
        sta sndp
@rts:   rts

; Background flash and sound effects.
update_fx:
        lda flash
        beq @bg
        dec flash
        lda flashc
        sta COLOR4
        jmp @snd
@bg:    lda #$00
        ldx mode
        bne @setbg
        lda #PAL_SPLASH_BG      ; the title: the picture's pink (COLBK also colours the text rows and the border)
@setbg: sta COLOR4
@snd:   lda sndk
        beq @plain
        jmp sfx_play
@plain: lda snd
        beq @off
        dec snd
        and #$0F
        ora #$A0                ; pure tone
        sta sndhw+1
        lda sndf
        sta sndhw
        lda #0                  ; a plain tone does not leave an echo or a pop ringing
        sta sndhw+3
        sta sndhw+5
        sta sndhw+7
        jmp sfx_commit
@off:   lda mode
        beq @rts                ; the title tune is using the POKEY; a game sound effect is not
        ldx #7
        lda #0
@clr:   sta sndhw,x
        dex
        bpl @clr
        jmp sfx_commit
@rts:   rts

; One frame of a dot, an item or a jump. The frame count lives in sndp.
sfx_play:
        lda sndk
        cmp #SFX_DOT
        beq sfx_dot_play
        cmp #SFX_JUMP
        beq sfx_jump_play
        cmp #SFX_SLIDE
        beq sfx_slide_play
sfx_item_play:
        ldx sndp
        cpx #ITEM_FRAMES
        bcs sfx_stop
        inc sndp
        txa
        asl a
        asl a
        asl a                   ; 8 bytes a frame: freq, control, for each of the four voices
        tax
        ldy #0
@b:     lda item_fx,x
        sta sndhw,y
        inx
        iny
        cpy #8
        bcc @b
        jmp sfx_commit

; (Placed here so that every pattern's end is a short branch away.)
sfx_stop:
        lda #0
        sta sndk
        ldx #7
@c:     sta sndhw,x
        dex
        bpl @c
        jmp sfx_commit

sfx_jump_play:
        ldx sndp
        cpx #JUMP_FRAMES
        bcs sfx_stop
        inc sndp
        txa
        asl a
        asl a
        asl a
        tax
        ldy #0
@b:     lda jump_fx,x
        sta sndhw,y
        inx
        iny
        cpy #8
        bcc @b
        jmp sfx_commit

sfx_slide_play:
        ldx sndp
        cpx #SLIDE_FRAMES
        bcs sfx_stop
        inc sndp
        txa
        asl a
        asl a
        asl a
        tax
        ldy #0
@b:     lda slide_fx,x
        sta sndhw,y
        inx
        iny
        cpy #8
        bcc @b
        jmp sfx_commit

sfx_dot_play:
        ldx sndp
        cpx #DOT_FRAMES
        bcs sfx_stop
        inc sndp
        lda sndalt
        and #1
        tay
        lda dot_pitch,y
        sta tmp                 ; the tone in front this dot
        clc
        adc #1                  ; the echo is that same tone, one step flat
        sta tmp2
        lda dot_lead,x
        jsr sfx_v1
        lda dot_echo,x
        jsr sfx_v2
        lda #0                  ; the tick is two voices; a pop's crack must not hang on
        sta sndhw+5
        sta sndhw+7
        jmp sfx_commit

; Copy sndhw to the four voices. The POKEY registers do not read back, so the copy is what a test reads.
sfx_commit:
        ldy #7
@c:     lda sndhw,y
        sta AUDF1,y
        dey
        bpl @c
        rts

; A is a volume, 0 for silence. Voice 1 is pitched from tmp, voice 2 from tmp2, both pure tones.
; The bytes are staged in sndhw; the caller writes them to the chip.
sfx_v1:
        beq @z
        ora #$A0
        sta sndhw+1
        lda tmp
        sta sndhw
        rts
@z:     sta sndhw+1
        rts

sfx_v2:
        beq @z
        ora #$A0
        sta sndhw+3
        lda tmp2
        sta sndhw+2
        rts
@z:     sta sndhw+3
        rts

; ---------------------------------------------------------------------------
; Timed tiles: bomb blocks and vanishing blocks. Stepping on one starts a fuse; the table holds the
; blocks that are doing something. A bomb block flashes, then blows up (killing anything in the blast
; zone, one tile either side and two above, and setting off bomb blocks next to it). A vanishing
; block flickers, vanishes, and comes back once the player is out of the way.
timed_reset:
        lda #0
        sta tr_t                ; (the map is freshly copied: no trampoline is mid-bounce)
        ldx #7
        lda #$FF
@l:     sta tt_ph,x
        dex
        bpl @l
        rts

; Start the fuse of the bomb or vanishing block under the feet, if there is one.
arm_under:
        lda state
        bne @rts                ; only when standing
        lda px
        sta tx
        lda py
        clc
        adc #SPR_H
        sta ty
        jsr arm_at
        lda px
        clc
        adc #3
        sta tx
        lda py
        clc
        adc #SPR_H
        sta ty
        jmp arm_at
@rts:   rts

; Arm the tile at (tx,ty) if it is a bomb or vanishing block.
arm_at:
        jsr get_tile
        pha
        ldy #0
        lda (ptr),y             ; the byte as drawn, end caps and all
        sta tt_o
        pla
        cmp #T_EXPLOSIVE
        beq @e
        cmp #T_EXPLOSIVE_B
        beq @e
        cmp #T_VANISH
        beq @v
        cmp #T_VANISH_B
        beq @v
        rts
@e:     lda #KIND_EXPL
        sta tt_k
        lda #FUSE_EXPL
        bne @go
@v:     lda #KIND_VANISH
        sta tt_k
        lda #FUSE_VANISH
@go:    sta tt_f
        lda tx
        lsr a
        lsr a
        sta tt_c
        lda ty
        lsr a
        lsr a
        lsr a
        sta tt_r
        ; fall through

; Put tile (tt_c,tt_r) of kind tt_k in the table with fuse tt_f, unless it is already there.
arm_cell:
        ldx #7
@find:  lda tt_ph,x
        cmp #$FF
        beq @nx
        lda tt_col,x
        cmp tt_c
        bne @nx
        lda tt_row,x
        cmp tt_r
        beq @rts
@nx:    dex
        bpl @find
        ldx #7
@free:  lda tt_ph,x
        cmp #$FF
        beq @put
        dex
        bpl @free
@rts:   rts
@put:   lda tt_o
        sta tt_orig,x
        lda tt_c
        sta tt_col,x
        lda tt_r
        sta tt_row,x
        lda tt_k
        sta tt_kind,x
        lda tt_f
        sta tt_t,x
        lda #PH_FUSE
        sta tt_ph,x
        lda #$60                ; the fuse being lit
        sta sndf
        lda #3
        jmp sfx_note            ; X is the slot, and sfx_note keeps it

; Write tile A into the screen cell of slot X.
set_cell:
        pha
        ldy tt_row,x
        lda row_lo,y
        clc
        adc tt_col,x
        sta ptr
        lda row_hi,y
        adc #0
        sta ptr+1
        pla
        ldy #0
        sta (ptr),y
        rts

; C set if the player overlaps the tile of slot X.
player_in_cell:
        lda tt_col,x
        asl a
        asl a
        sta ov_x
        lda tt_row,x
        asl a
        asl a
        asl a
        sta ov_y
        lda px
        clc
        adc #3
        cmp ov_x
        bcc @no
        lda ov_x
        clc
        adc #3
        cmp px
        bcc @no
        lda py
        clc
        adc #15
        cmp ov_y
        bcc @no
        lda ov_y
        clc
        adc #7
        cmp py
        bcc @no
        sec
        rts
@no:    clc
        rts

update_timed:
        ldx #7
@slot:  lda tt_ph,x
        cmp #$FF
        bne @live
        jmp @next
@live:  cmp #PH_GONE
        beq @gone
        bcs @boom               ; PH_BOOM
        dec tt_t,x              ; ---- fuse burning
        beq @burst
        lda tt_kind,x
        bne @vflick
        lda tt_t,x              ; bomb block: flash every 4 frames
        and #4
        beq @e0
        lda #T_EXPLOSIVE_B
        bne @put
@e0:    lda tt_orig,x
        bne @put
@vflick:
        lda tt_t,x              ; vanishing block: flicker every 2 frames
        and #2
        beq @v0
        lda #T_VANISH_B
        bne @put
@v0:    lda tt_orig,x
@put:   jsr set_cell
        jmp @next
@burst: lda tt_kind,x
        bne @vanish
        jsr explode
        jmp @next
@vanish:
        lda #T_EMPTY
        jsr set_cell
        lda #PH_GONE
        sta tt_ph,x
        lda #VANISH_BACK
        sta tt_t,x
        jmp @next
@gone:  dec tt_t,x
        bne @next
        jsr player_in_cell      ; do not come back inside the player
        bcs @wait
        lda tt_orig,x
        jsr set_cell
        lda #$FF
        sta tt_ph,x
        jmp @next
@wait:  lda #1
        sta tt_t,x
        jmp @next
@boom:  dec tt_t,x
        bne @next
        lda #T_EMPTY
        jsr set_cell
        lda #$FF
        sta tt_ph,x
@next:  dex
        bmi @done
        jmp @slot
@done:  rts

; ---------------------------------------------------------------------------
; Teleporters. Teleport tiles (T_TELEPORT, and T_TELEPORT_ONCE, which is spent after one use) that touch left, right, above
; or below are ONE teleporter. Stand on the ground on any tile of one for a second (fps frames in a row; walking along it
; counts, leaving it or jumping starts again) and he dissolves and is rebuilt on the NEXT teleporter: the teleporters are
; ordered by their first tile in reading order (top row first, then leftmost), the one after the last is the first, and he
; arrives standing on the next one's first tile. A one-use teleporter he leaves turns into plain brick (all of its tiles),
; which takes it out of the order. A teleporter he arrives on does not charge until he has stepped off it.
; There is no table of teleporters: the groups are found on the screen when it is needed, with a flood fill (tp_fill)
; that marks the tiles it has seen by changing their bytes (so a level poked into screen RAM works), and the marks are
; all taken off again before the game goes on (tp_clean).
; While he charges the pad flickers: every 4 frames the group's tiles are flipped between the byte and the byte + 128
; (a `glow` tile of assets/tiles.txt: the same glyph with pixel value 3 in the other colour).

; C set if his feet are on a teleport tile (the tile under px or px+3); then tp_k is its kind (the plain tile) and
; tp_c, tp_r its column and row.
tp_under:
        lda py
        clc
        adc #SPR_H
        sta ty
        lda px
        sta tx
        jsr @look
        bcs @rts
        lda px
        clc
        adc #3
        sta tx
@look:  jsr get_tile            ; (a glowing tile comes back as its plain tile)
        cmp #T_TELEPORT
        beq @yes
        cmp #T_TELEPORT_ONCE
        beq @yes
        clc
        rts
@yes:   sta tp_k
        lda tx
        lsr a
        lsr a
        sta tp_c
        lda ty
        lsr a
        lsr a
        lsr a
        sta tp_r
        sec
@rts:   rts

; One frame of play: count the seconds on a teleporter.
tp_update:
        lda state
        bne @off                ; only standing on the ground counts
        jsr tp_under
        bcc @off
        lda tp_lock
        bne @rts                ; he has just arrived: step off and on again to use it
        inc tp_t
        lda tp_t
        and #3
        bne @cmp
        jsr tp_flip             ; flicker: 4 frames one colour, 4 the other
@cmp:   lda tp_t
        cmp fps
        bcs tp_go               ; a second: away
@rts:   rts
@off:   lda #0
        sta tp_lock
        lda tp_t
        beq @rts
        and #4                  ; he stepped off (or jumped): the pad's colour back to the plain one
        beq @zero
        jsr tp_flip
@zero:  lda #0
        sta tp_t
        rts

; A second has passed: work out where he goes and start the teleport, or (no other teleporter) do nothing.
tp_go:
        lda tp_t
        and #4
        beq @plain
        jsr tp_flip             ; (plain colour again)
@plain: lda #0
        sta tp_t
        jsr tp_dest
        bcs @send
        lda #1
        sta tp_lock             ; nowhere to go: nothing to do until he steps off
        rts
@send:  lda #M_TELE
        sta mode
        lda #0
        sta mtimer
        sta vx
        sta vfrac
        sta land_t
        sta last_st
        sta moved
        lda #FR_STAND
        clc
        adc face
        sta frame
        rts

; Halfway through the teleport: he reappears at the destination (standing on the first tile of the teleporter, which is
; one tile wide as he is: px = 4 * column, his feet on the top line of the tile), and a one-use pad he left is spent.
tp_move:
        lda tp_dc
        asl a
        asl a
        sta px
        lda tp_dr
        asl a
        asl a
        asl a
        sec
        sbc #SPR_H
        sta py
        lda tp_k
        cmp #T_TELEPORT_ONCE
        bne @rts
        sta tp_a                ; the whole pad of the one he left turns into plain brick
        lda #T_BRICK
        sta tp_b
        jsr tp_start
        jmp tp_fill
@rts:   rts

; Flip the glow of the teleporter at tp_c, tp_r (its byte <-> its byte + 128, for the whole group).
tp_flip:
        jsr tp_start
        jsr tp_at
        sta tp_a
        eor #$80
        sta tp_b
        jmp tp_fill

tp_start:                       ; tcx, tcy and X, Y = tp_c, tp_r
        ldx tp_c
        stx tcx
        ldy tp_r
        sty tcy
        rts

; A = the screen byte at column X, row Y; ptr points to it, Y = 0.
tp_at:
        txa
        clc
        adc row_lo,y
        sta ptr
        lda row_hi,y
        adc #0
        sta ptr+1
        ldy #0
        lda (ptr),y
        rts

; Flood fill: every tile that touches (left, right, above, below) the one at tcx, tcy and holds tp_a, itself included,
; is changed to tp_b. Afterwards tp_mr, tp_mc are the first of them in reading order. Each tile is changed when it is put
; on the stack (two bytes: column, row, pushed here and not in a subroutine, whose return address would be in the way), so
; the stack holds at most one entry per tile of the group.
tp_fill:
        lda #$FF
        sta tp_mr
        lda #0
        sta tp_n
        lda tcx
        sta tmp
        lda tcy
        sta tmp2
        jsr tp_visit
        bcc @done
        lda tmp
        pha
        lda tmp2
        pha
        inc tp_n
@pop:   lda tp_n
        beq @done
        dec tp_n
        pla
        sta tcy
        pla
        sta tcx
        lda tcy                 ; first in reading order so far?
        cmp tp_mr
        bcc @new
        bne @nomin
        lda tcx
        cmp tp_mc
        bcs @nomin
@new:   lda tcy
        sta tp_mr
        lda tcx
        sta tp_mc
@nomin: ldx #3                  ; the four neighbours (nb_dc, nb_dr: left, right, up, down)
@dir:   lda tcx
        clc
        adc nb_dc,x
        cmp #COLS               ; (off the left edge wraps to 255)
        bcs @skip
        sta tmp
        lda tcy
        clc
        adc nb_dr,x
        cmp #ROWS
        bcs @skip
        sta tmp2
        jsr tp_visit
        bcc @skip
        lda tmp
        pha
        lda tmp2
        pha
        inc tp_n
@skip:  dex
        bpl @dir
        bmi @pop                ; (always)
@done:  rts

; C set (and the tile at column tmp, row tmp2 changed to tp_b) if it holds tp_a and the stack has room. Keeps X.
tp_visit:
        ldy tmp2
        lda row_lo,y
        clc
        adc tmp
        sta ptr
        lda row_hi,y
        adc #0
        sta ptr+1
        ldy #0
        lda (ptr),y
        cmp tp_a
        bne @no
        lda tp_n
        cmp #MAX_TP_STACK
        bcs @no
        lda tp_b
        sta (ptr),y
        sec
        rts
@no:    clc
        rts

; Find the teleporter after the one at tp_c, tp_r: C set and tp_dc, tp_dr = its first tile; clear if there is none.
; The screen is left as it was.
tp_dest:
        jsr tp_search
        php
        jsr tp_clean
        plp
        rts

; The order is by first tile in reading order, cyclic. Mark the group he stands on (T_MARK) and find its first tile
; (tp_hr, tp_hc). Pass 1: look at the tiles after it, in reading order; a teleport tile that is not marked belongs to a group
; not seen yet, which is filled with its byte + 128 (seen): if the first tile of that group is this tile it is the first
; teleporter after his (the groups come in order of their first tile, so no other group can lie in between); otherwise
; that group starts before his and has only been marked as seen. Pass 2 (none found after his): the first teleport tile on
; the screen that is not in his group (marked) is the first tile of the first teleporter.
tp_search:
        lda tp_k
        sta tp_a
        lda #T_MARK
        sta tp_b
        jsr tp_start
        jsr tp_fill
        lda tp_mr
        sta tp_hr
        sta tp_dr
        lda tp_mc
        sta tp_hc
        sta tp_dc
        inc tp_dc               ; start with the tile after it
@row:   ldy tp_dr
        cpy #ROWS
        bcs @pass2
        lda row_lo,y
        sta ptr2
        lda row_hi,y
        sta ptr2+1
        ldy tp_dc
@cell:  cpy #COLS
        bcs @next
        lda (ptr2),y
        cmp #T_TELEPORT
        beq @cand
        cmp #T_TELEPORT_ONCE
        bne @adv
@cand:  sty tp_dc
        sta tp_a
        ora #$80
        sta tp_b
        sty tcx
        lda tp_dr
        sta tcy
        jsr tp_fill
        ldy tp_dc
        lda tp_mr
        cmp tp_dr
        bne @adv
        cpy tp_mc
        beq @found              ; this tile is the first of its group
@adv:   iny
        bne @cell
@next:  lda #0
        sta tp_dc
        inc tp_dr
        bne @row
@found: sec
        rts
@pass2: lda #1
        sta tp_dr
@wrow:  ldy tp_dr
        cpy #ROWS
        bcs @none
        lda row_lo,y
        sta ptr2
        lda row_hi,y
        sta ptr2+1
        ldy #0
@wcell: lda (ptr2),y
        and #$7F                ; (seen or not)
        cmp #T_TELEPORT
        beq @wfound
        cmp #T_TELEPORT_ONCE
        beq @wfound
        iny
        cpy #COLS
        bcc @wcell
        inc tp_dr
        bne @wrow
@none:  clc
        rts
@wfound:
        sty tp_dc
        sec
        rts

; Take the marks off the screen: T_MARK back to the kind of the teleporter he stands on, bytes 253 and 254 (seen) to the
; plain tile.
tp_clean:
        lda #<SCREEN
        sta ptr
        lda #>SCREEN
        sta ptr+1
        ldx #4
@page:  ldy #0
@l:     lda (ptr),y
        cmp #T_MARK
        bne @seen
        lda tp_k
        sta (ptr),y
        bne @nx                 ; (never 0)
@seen:  cmp #T_TELEPORT|$80
        bcc @nx
        cmp #(T_TELEPORT_ONCE|$80)+1
        bcs @nx
        and #$7F
        sta (ptr),y
@nx:    iny
        bne @l
        inc ptr+1
        dex
        bne @page
        rts

; ---------------------------------------------------------------------------
; The trampoline's rubber band. When he bounces, the mat of the whole connected run he landed on (tiles of the trampoline
; family on that row, caps included in the count) sags like a stretched rubber band and wobbles back: every second frame
; the run's middle tiles are swapped for another picture (TRAMPOLINE_S1..S3, the mat 1 to 3 lines lower, or _TAUT, the
; band stretched thin), 26 frames in all, then the plain tiles go back. Only that run's screen tiles change (other
; trampolines do not move, like a vanishing block), the game treats every picture as the trampoline (tile_canon), the end
; caps are the posts it is anchored to and never change. A new bounce finishes the old animation first; a new level
; (timed_reset) clears it.
; The sag of a tile is the smallest of: the amplitude (tramp_amp), one more than its distance from the end of the run
; (tapering to the posts), and 3 - half its distance from the column he landed in (deepest there, at least 1).

; Begin the animation for the run of the tile at column tt_f, row tt_r (where he has landed).
tramp_start:
        lda tr_t
        beq @idle
        jsr tramp_restore       ; (another run, or this one again)
@idle:  lda tt_r
        sta tr_row
        lda tt_f
        sta tr_c
        jsr tramp_rowptr
        ldy tr_c                ; the left end of the run
@left:  tya
        beq @lend
        dey
        lda (ptr),y
        tax
        lda tile_canon,x
        cmp #T_TRAMPOLINE
        beq @left
        iny
@lend:  sty tr_l
        ldy tr_c                ; the right end
@right: cpy #39
        bcs @rend
        iny
        lda (ptr),y
        tax
        lda tile_canon,x
        cmp #T_TRAMPOLINE
        beq @right
        dey
@rend:  sty tr_r
        lda #1
        sta tr_t
        rts

; ptr -> the first byte of row tr_row of the screen.
tramp_rowptr:
        ldx tr_row
        lda row_lo,x
        sta ptr
        lda row_hi,x
        sta ptr+1
        rts

; One frame of the animation (called every frame of play).
tramp_anim:
        lda tr_t
        beq @rts
        sec
        sbc #1
        lsr a
        tax                     ; the step: 2 frames each
        lda tramp_amp,x
        bmi @end
        sta tr_a
        lda tr_t
        lsr a
        bcc @next               ; the second frame of a step: the picture stays
        jsr tramp_draw
@next:  inc tr_t
@rts:   rts
@end:   jmp tramp_restore

; Put the plain tiles back and stop.
tramp_restore:
        lda #0
        sta tr_a
        jsr tramp_draw
        lda #0
        sta tr_t
        rts

; Draw the run (columns tr_l..tr_r of row tr_row) at amplitude tr_a: 0 = plain, 1..3 = sagging, 4 = taut. End caps are left alone.
tramp_draw:
        jsr tramp_rowptr
        lda tr_l
        sta tr_i
@col:   ldy tr_i
        lda (ptr),y
        sec
        sbc #T_TRAMPOLINE_L
        cmp #3
        bcc @skip               ; an end cap
        ldx #4
        lda tr_a
        cmp #4
        bcs @put                ; taut: the same for every tile
        sta tmp                 ; the sag so far: the amplitude
        lda tr_i                ; distance from the nearer end of the run, plus one
        sec
        sbc tr_l
        sta tmp2
        lda tr_r
        sec
        sbc tr_i
        cmp tmp2
        bcs @e
        sta tmp2
@e:     inc tmp2
        lda tmp2
        cmp tmp
        bcs @n1
        sta tmp
@n1:    lda tr_i                ; distance from where he landed, halved
        sec
        sbc tr_c
        bcs @pos
        eor #$FF
        clc
        adc #1
@pos:   lsr a
        sta tmp2
        lda #3
        sec
        sbc tmp2
        bcc @one
        bne @have
@one:   lda #1
@have:  cmp tmp
        bcs @n2
        sta tmp
@n2:    ldx tmp
@put:   lda tramp_tile,x
        ldy tr_i
        sta (ptr),y
@skip:  inc tr_i
        lda tr_i
        cmp tr_r
        bcc @col
        beq @col
        rts

; The bomb block of slot X goes off.
explode:
        lda #PH_BOOM
        sta tt_ph,x
        lda #BOOM_FRAMES
        sta tt_t,x
        lda #T_BOOM
        jsr set_cell
        lda #$28
        sta sndf
        lda #14
        jsr sfx_note            ; X is the slot
        lda #$28                ; orange flash
        sta flashc
        lda #5
        sta flash
        lda tt_col,x            ; blast zone: from one tile left of the block to one tile right,
        asl a                   ; from two tiles above it to its bottom
        asl a
        sec
        sbc #4
        sta ov_x
        lda tt_row,x
        asl a
        asl a
        asl a
        sec
        sbc #16
        bcs @top
        lda #0
@top:   sta ov_y
        lda px
        clc
        adc #3
        cmp ov_x
        bcc @safe
        lda ov_x
        clc
        adc #11
        cmp px
        bcc @safe
        lda py
        clc
        adc #15
        cmp ov_y
        bcc @safe
        lda tt_row,x            ; ... and only his feet count: below the block, his head in it, he is safe
        asl a
        asl a
        asl a
        clc
        adc #7
        sta tmp
        lda py
        clc
        adc #15
        cmp tmp
        beq @hit
        bcs @safe
@hit:   stx tt_i
        jsr die
        ldx tt_i
@safe:  stx tt_i                ; chain reaction: bomb blocks next to this one
        ldy #3
@nb:    sty tt_j
        ldx tt_i
        lda tt_col,x
        clc
        adc nb_dc,y
        sta tt_c
        lda tt_row,x
        clc
        adc nb_dr,y
        sta tt_r
        lda tt_c
        asl a
        asl a
        sta tx
        lda tt_r
        asl a
        asl a
        asl a
        sta ty
        jsr get_tile
        pha
        ldy #0
        lda (ptr),y
        sta tt_o
        pla
        cmp #T_EXPLOSIVE
        beq @arm
        cmp #T_EXPLOSIVE_B
        bne @nbnext
@arm:   lda #KIND_EXPL
        sta tt_k
        lda #CHAIN_FUSE
        sta tt_f
        jsr arm_cell
@nbnext:
        ldy tt_j
        dey
        bpl @nb
        ldx tt_i
        rts

; ---------------------------------------------------------------------------
; Sliding platforms. Each run is wall tiles until a jump falls across it (within two tiles of its top, and a tile
; before he reaches it). Then the run steps one tile a frame: along itself for the two directions it points, and
; bodily sideways for the other two. It stops at a tile that is not empty, or at the screen (never the score row).
; The fall afterwards is the ordinary one.
load_slides:
        ldx #7
        lda #0
@z:     sta lk_sl,x             ; (nothing is moved by a button until the table says so)
        dex
        bpl @z
        ldx lvlidx
        lda level_sl_lo,x
        sta ptr
        lda level_sl_hi,x
        sta ptr+1
        ldy #0
        lda (ptr),y
        sta sl_n
        beq @rts
        iny
        ldx #0
@rec:   lda (ptr),y
        sta sl_c,x
        iny
        lda (ptr),y
        sta sl_r,x
        iny
        lda (ptr),y
        sta lk_ty               ; (bit 7 here is "a button moves it": see load_links)
        and #$7F                ; bit 7 is "moving", and a fresh level is not
        sta sl_a,x
        lda lk_ty
        and #$80
        sta lk_sl,x
        iny
        inx
        cpx sl_n
        bcc @rec
@rts:   rts

; Byte at column tcx, row tcy. Clobbers Y and ptr.
slide_get:
        ldy tcy
        lda row_lo,y
        clc
        adc tcx
        sta ptr
        lda row_hi,y
        adc #0
        sta ptr+1
        ldy #0
        lda (ptr),y
        rts

; Store A at column tcx, row tcy. Clobbers Y and ptr.
slide_put:
        pha
        ldy tcy
        lda row_lo,y
        clc
        adc tcx
        sta ptr
        lda row_hi,y
        adc #0
        sta ptr+1
        pla
        ldy #0
        sta (ptr),y
        rts

; Cell a_fp of slider X: its column in tcx and its row in tcy.
slide_src:
        lda sl_a,x
        and #$40
        beq @col
        lda sl_c,x
        clc
        adc a_fp
        sta tcx
        lda sl_r,x
        sta tcy
        rts
@col:   lda sl_c,x
        sta tcx
        lda sl_r,x
        clc
        adc a_fp
        sta tcy
        rts

; The cell that one would move into. C set when that cell is off the board (or on the score row).
slide_dest:
        jsr slide_src
        lda pg_k
        beq @right
        cmp #1
        beq @left
        cmp #2
        beq @down
        lda tcy
        cmp #2
        bcc @bad
        dec tcy
        clc
        rts
@right: lda tcx
        cmp #39
        bcs @bad
        inc tcx
        clc
        rts
@left:  lda tcx
        beq @bad
        dec tcx
        clc
        rts
@down:  lda tcy
        cmp #23
        bcs @bad
        inc tcy
        clc
        rts
@bad:   sec
        rts

; A cap of brick becomes plain brick. A dot that is still there stays a dot (an eaten one is already plain brick).
slide_bare:
        tay
        lda tile_flags,y
        and #F_DOT
        beq @plain
        tya
        rts
@plain: lda #T_BRICK
        rts

; Z set when the tile in A is brick, a cap of brick, or a brick with a dot. X is kept.
slide_brickish:
        stx tmp
        tax
        lda tile_canon,x
        cmp #T_BRICK
        php
        ldx tmp
        plp
        rts

; The plain brick at (tcx, tcy) gets the end cap its new neighbours call for.
slide_recap:
        lda #0
        sta a_ft                ; bit 0: the left side is open. bit 1: the right side
        lda tcx
        beq @lopen
        dec tcx
        jsr slide_get
        jsr slide_brickish
        beq @lclose
@lopen: lda a_ft
        ora #1
        sta a_ft
@lclose:
        jsr slide_src
        lda tcx
        cmp #39
        bcs @ropen
        inc tcx
        jsr slide_get
        jsr slide_brickish
        beq @rclose
@ropen: lda a_ft
        ora #2
        sta a_ft
@rclose:
        jsr slide_src
        lda a_ft
        beq @rts
        cmp #1
        beq @left
        cmp #2
        beq @right
        lda #T_BRICK_LR
        jmp slide_put
@left:  lda #T_BRICK_L
        jmp slide_put
@right: lda #T_BRICK_R
        jmp slide_put
@rts:   rts

; Caps on the run, after it has moved. Dots stay where they were carried.
slide_caps:
        lda #0
        sta a_fp
@next:  jsr slide_src
        jsr slide_get
        cmp #T_BRICK_DOT
        beq @skip
        cmp #T_BRICK
        bne @skip
        jsr slide_recap
@skip:  inc a_fp
        lda a_fp
        cmp pk
        bcc @next
        rts

; Shift the run one tile in pg_k. The cell it moves into is empty. Caps and remaining dots come along.
slide_carry:
        jsr sfx_scrape
        lda pk
        sta a_fp
@push:  dec a_fp
        jsr slide_src
        jsr slide_get
        jsr slide_bare
        pha
        lda a_fp
        bne @push
        lda #0
        sta a_fp
@clr:   jsr slide_src
        lda #0
        jsr slide_put
        inc a_fp
        lda a_fp
        cmp pk
        bcc @clr
        lda #0
        sta a_fp
@put:   jsr slide_dest
        pla
        jsr slide_put
        inc a_fp
        lda a_fp
        cmp pk
        bcc @put
        lda pg_k
        beq @pr
        cmp #1
        beq @pl
        cmp #2
        beq @pd
        dec sl_r,x
        jmp slide_caps
@pr:    inc sl_c,x
        jmp slide_caps
@pl:    dec sl_c,x
        jmp slide_caps
@pd:    inc sl_r,x
        jmp slide_caps

; Step slider X one tile. pg_k is its direction and pk its length. A blocked step leaves it where it is.
slide_step:
        lda sl_a,x
        and #$0F
        sta pk
        lda sl_a,x
        lsr a
        lsr a
        lsr a
        lsr a
        and #3
        sta pg_k
        lda sl_a,x
        and #$40
        bne @row
        lda pg_k
        cmp #2
        beq @down
        cmp #3
        beq @gou
        jmp @perp
@gou:   jmp @up
@row:   lda pg_k
        beq @right
        cmp #1
        beq @left
        jmp @perp
@left:  lda sl_c,x
        beq @stay
        sec
        sbc #1
        sta tcx
        lda sl_r,x
        sta tcy
        jsr slide_get
        bne @stay
        jmp slide_carry
@stay:  rts
@right: lda sl_c,x
        clc
        adc pk
        cmp #40
        bcs @stay
        sta tcx
        lda sl_r,x
        sta tcy
        jsr slide_get
        bne @stay
        jmp slide_carry
@down:  lda sl_r,x
        clc
        adc pk
        cmp #24
        bcs @stay
        sta tcy
        lda sl_c,x
        sta tcx
        jsr slide_get
        bne @stay
        jmp slide_carry
@up:    lda sl_r,x
        cmp #2
        bcc @stay
        sec
        sbc #1
        sta tcy
        lda sl_c,x
        sta tcx
        jsr slide_get
        bne @stay
        jmp slide_carry
@perp:  lda #0
        sta a_fp
@chk:   jsr slide_dest
        bcs @stop
        jsr slide_get
        bne @stop
        inc a_fp
        lda a_fp
        cmp pk
        bcc @chk
        jmp slide_carry
@stop:  jmp @stay

; C set when slider X should start moving: he is falling from a jump, within two tiles above it, and his
; body (or the tile he is jumping toward) crosses it. Jumping off it does not count.
slide_arm:
        lda state
        cmp #S_AIR
        bne @out
        lda jumped
        beq @out
        lda jt
        cmp #$FF
        beq @fall
@out:   jmp @no
@fall:
        lda sl_r,x
        asl a
        asl a
        asl a
        sta tcy                 ; the top of the platform
        lda py
        clc
        adc #SPR_H
        sta tcx                 ; his feet
        lda tcy
        cmp tcx
        beq @no
        bcc @no
        sec
        sbc tcx                 ; how far above it he still is
        cmp #17
        bcs @no
        lda px
        sta a_ft                ; left of the body
        clc
        adc #3
        sta a_fp                ; right of the body
        lda dyi
        and #$7F
        cmp #1
        bne @nright
        lda a_fp
        clc
        adc #4                  ; the tile he is about to reach
        sta a_fp
        jmp @span
@nright:
        cmp #2
        bne @span
        lda a_ft
        sec
        sbc #4
        bcs @lok
        lda #0
@lok:   sta a_ft
@span:  lda sl_a,x
        and #$40
        beq @narrow
        lda sl_a,x
        and #$0F
        asl a
        asl a                   ; a row is len tiles wide
        jmp @wide
@narrow:
        lda #4                  ; a column is one tile wide
@wide:  sta pk
        lda sl_c,x
        asl a
        asl a
        sta tcy                 ; left edge
        clc
        adc pk
        sta pk                  ; right edge, exclusive
        lda sl_x0               ; a platform he actually left does not slide
        cmp tcy
        bcc @cross
        cmp pk
        bcs @cross
        jmp @no
@cross: lda a_fp
        cmp tcy
        bcc @no
        lda a_ft
        cmp pk
        bcs @no
        sec
        rts
@no:    clc
        rts

update_slides:
        ldx #0
@lp:    cpx sl_n
        bcs @rts
        lda sl_a,x
        bmi @go
        lda lk_sl,x
        bne @next               ; a button moves this one: a jump across it does not
        jsr slide_arm
        bcc @next
        lda sl_a,x
        ora #$80
        sta sl_a,x
@go:    jsr slide_step
@next:  inx
        bne @lp
@rts:   rts

; ---------------------------------------------------------------------------
; Buttons and falling parts (the link layer: README.md, web/engine.js updateButtons / fire / updateGravity).
; The level's table is: buttons (count, then column, row, length, group each), link entries (count, then four bytes each:
; type * 16 + group, a, b, c; type 0 sets off the bomb or vanishing blocks of row b from column a, c of them, type 1 moves
; sliding platform a, type 2 releases falling part a), falling parts (count, then column, row, width, height each).
load_links:
        ldx lvlidx
        lda level_lk_lo,x
        sta ptr
        lda level_lk_hi,x
        sta ptr+1
        ldy #0
        lda (ptr),y
        sta lk_nb
        iny
        ldx #0
        cpx lk_nb
        bcs @nb
@b:     lda (ptr),y
        sta lk_c,x
        iny
        lda (ptr),y
        sta lk_r,x
        iny
        lda (ptr),y
        sta lk_l,x
        iny
        lda (ptr),y
        sta lk_g,x
        iny
        lda #0
        sta lk_d,x
        inx
        cpx lk_nb
        bcc @b
@nb:    lda (ptr),y
        sta lk_nl
        iny
        tya                     ; the entries stay in the level data: remember where
        clc
        adc ptr
        sta lk_p
        lda ptr+1
        adc #0
        sta lk_p+1
        lda lk_nl
        asl a
        asl a
        sta lk_ty
        tya
        clc
        adc lk_ty
        tay                     ; past the entries
        lda (ptr),y
        sta gv_n
        iny
        ldx #0
        cpx gv_n
        bcs @rts
@g:     lda (ptr),y
        sta gv_c,x
        iny
        lda (ptr),y
        sta gv_r,x
        iny
        lda (ptr),y
        sta gv_w,x
        iny
        lda (ptr),y
        sta gv_h,x
        iny
        lda #0
        sta gv_on,x
        inx
        cpx gv_n
        bcc @g
@rts:   rts

; Once a frame: a button is down while he stands on it (on the ground, his feet in its row, any of his columns over it) or
; a falling part rests on it. The frame it goes down it sets its group off. It comes up when neither is so.
update_buttons:
        ldx #0
@lp:    cpx lk_nb
        bcs @rts
        stx lk_i
        jsr btn_held
        bcs @down
        lda state
        bne @up                 ; standing only
        lda py
        clc
        adc #SPR_H
        lsr a
        lsr a
        lsr a
        cmp lk_r,x
        bne @up
        lda px
        lsr a
        lsr a
        sta tmp                 ; his left column
        lda px
        clc
        adc #3
        lsr a
        lsr a
        sta tmp2                ; his right column
        lda lk_c,x
        clc
        adc lk_l,x              ; one past the button's last column
        cmp tmp
        beq @up
        bcc @up                 ; his left column is past it
        lda tmp2
        cmp lk_c,x
        bcc @up                 ; his right column is before it
@down:  lda lk_d,x
        bne @next
        lda #1
        sta lk_d,x
        lda #T_BUTTON_DOWN
        jsr btn_draw
        ldx lk_i
        lda lk_g,x
        jsr btn_fire
        jmp @next
@up:    lda lk_d,x
        beq @next
        lda #0
        sta lk_d,x
        lda #T_BUTTON
        jsr btn_draw
@next:  ldx lk_i
        inx
        bne @lp
@rts:   rts

; Draw button X in tile A.
btn_draw:
        sta tmp
        ldy lk_r,x
        lda row_lo,y
        clc
        adc lk_c,x
        sta ptr
        lda row_hi,y
        adc #0
        sta ptr+1
        ldy lk_l,x
        dey
        lda tmp
@l:     sta (ptr),y
        dey
        bpl @l
        rts

; C set if a falling part rests on button X (its bottom row is the one above, and it is over some of the button).
btn_held:
        ldy #0
@j:     cpy gv_n
        bcs @no
        lda gv_r,y
        clc
        adc gv_h,y
        cmp lk_r,x
        bne @nx
        lda lk_c,x
        clc
        adc lk_l,x
        cmp gv_c,y
        beq @nx
        bcc @nx                 ; the part starts at or beyond the button's end
        lda gv_c,y
        clc
        adc gv_w,y
        cmp lk_c,x
        beq @nx
        bcc @nx                 ; the part ends at or before the button's start
        sec
        rts
@nx:    iny
        bne @j
@no:    clc
        rts

; Set off everything in group A: walk the link table.
btn_fire:
        sta lk_gn
        lda #0
        sta lk_e
@e:     lda lk_e
        lsr a
        lsr a
        cmp lk_nl
        bcc @more
        rts
@more:  lda lk_p
        sta ptr
        lda lk_p+1
        sta ptr+1
        ldy lk_e
        lda (ptr),y
        sta lk_ty
        iny
        lda (ptr),y
        sta lk_ta
        iny
        lda (ptr),y
        sta lk_tb
        iny
        lda (ptr),y
        sta lk_tc
        lda lk_ty
        and #$0F
        cmp lk_gn
        bne @next
        lda lk_ty
        lsr a
        lsr a
        lsr a
        lsr a
        beq @arm
        cmp #1
        beq @slide
        ldx lk_ta               ; release a falling part
        lda #1
        sta gv_on,x
        bne @next
@slide: ldx lk_ta
        lda sl_a,x
        ora #$80
        sta sl_a,x
        bne @next
@arm:   lda #0
        sta lk_ti
@a:     lda lk_ta
        clc
        adc lk_ti
        asl a
        asl a
        sta tx
        lda lk_tb
        asl a
        asl a
        asl a
        sta ty
        jsr arm_at
        inc lk_ti
        lda lk_ti
        cmp lk_tc
        bcc @a
@next:  lda lk_e
        clc
        adc #4
        sta lk_e
        jmp @e
@rts:   rts

; Once a frame: every released part falls a row, as one piece, unless anything at all is under it.
update_gravity:
        ldx #0
@lp:    cpx gv_n
        bcs @rts
        lda gv_on,x
        beq @next
        stx lk_i
        jsr grav_step
        ldx lk_i
@next:  inx
        bne @lp
@rts:   rts

; Move falling part X down a row. It stops (and is released no more) on the bottom row or on anything that is not empty.
; It kills him if the row it moved into overlaps his body.
grav_step:
        lda gv_r,x
        clc
        adc gv_h,x
        cmp #24
        bcc @in
        jmp @stop
@in:    tay
        lda row_lo,y
        clc
        adc gv_c,x
        sta ptr
        lda row_hi,y
        adc #0
        sta ptr+1               ; the row under it
        ldy gv_w,x
        dey
@chk:   lda (ptr),y
        beq @empty
        jmp @stop
@empty: dey
        bpl @chk
        lda ptr                 ; copy its rows down, the bottom one first
        sec
        sbc #40
        sta ptr
        lda ptr+1
        sbc #0
        sta ptr+1
        lda gv_h,x
        sta lk_ti
@row:   ldy gv_w,x
        dey
@cell:  lda (ptr),y
        sty lk_ty
        pha
        tya
        clc
        adc #40
        tay
        pla
        sta (ptr),y
        ldy lk_ty
        dey
        bpl @cell
        lda ptr
        sec
        sbc #40
        sta ptr
        lda ptr+1
        sbc #0
        sta ptr+1
        dec lk_ti
        bne @row
        lda ptr                 ; the row it left (the one under ptr now)
        clc
        adc #40
        sta ptr
        lda ptr+1
        adc #0
        sta ptr+1
        ldy gv_w,x
        dey
        lda #0
@z:     sta (ptr),y
        dey
        bpl @z
        inc gv_r,x
        lda gv_c,x              ; does it overlap his body now?
        asl a
        asl a
        sta lk_tb               ; left edge, pixels
        lda px
        clc
        adc #3
        cmp lk_tb
        bcc @rts
        lda gv_w,x
        asl a
        asl a
        clc
        adc lk_tb
        sta lk_tc               ; right edge, exclusive
        lda px
        cmp lk_tc
        bcs @rts
        lda gv_r,x
        asl a
        asl a
        asl a
        sta lk_tb               ; top edge
        lda py
        clc
        adc #15
        cmp lk_tb
        bcc @rts
        lda gv_h,x
        asl a
        asl a
        asl a
        clc
        adc lk_tb
        sta lk_tc
        lda py
        cmp lk_tc
        bcs @rts
        jmp die
@stop:  lda #0
        sta gv_on,x
@rts:   rts

; ---------------------------------------------------------------------------
; Blades: a 7-tile hazard. Each wedge walks in from its end, two pixels a tenth of a second, then back out.
; They sit open for two seconds first. A delay is half-seconds after the first blade; none matches the first.
; The ride is 8 half-seconds: open, open, closing, shut, shut, opening, open, open. Touching a blade tile kills.
load_blades:
        lda #0
        sta bl_f
        sta bl_h
        sta bl_s
        ldx lvlidx
        lda level_bl_lo,x
        sta ptr
        lda level_bl_hi,x
        sta ptr+1
        ldy #0
        lda (ptr),y
        sta bl_n
        beq @rts
        ldy #3                  ; the first record's delay
        lda (ptr),y
        cmp #$FF
        bne @base
        lda #0
@base:  sta bl_a
        ldx #0
        ldy #1
@rec:   lda (ptr),y
        sta bl_c,x
        iny
        lda (ptr),y
        sta bl_r,x
        iny
        lda (ptr),y
        iny
        cmp #$FF
        bne @off
        lda bl_a
@off:   and #7                  ; half-seconds after the first blade
        sta tmp
        asl a
        asl a
        clc
        adc tmp                 ; the same delay in tenths of a second (0 .. 35)
        sta bl_o,x
        inx
        cpx bl_n
        bcc @rec
@rts:   rts

blade_anim:
        lda bl_n
        beq @out
        inc bl_f
        lda fps                 ; a tenth of a second, in frames (fps/10)
        ldx #0
        sec
@div:   sbc #10
        bcc @tenth
        inx
        bcs @div
@tenth: cpx bl_f
        beq @step
        bcs blade_draw          ; not a tenth yet
@step:  lda #0
        sta bl_f
        lda bl_s
        cmp #36                 ; longer than a 7 half-second delay, so every blade has joined the cycle
        bcs @h
        inc bl_s
@h:     inc bl_h
        lda bl_h
        cmp #BLADE_LEN
        bcc blade_draw
        lda #0
        sta bl_h
        jmp blade_draw
@out:   rts
blade_draw:
        lda bl_n
        beq @rts
        ldx #0
@one:   cpx bl_n
        bcs @rts
        stx bl_i
        lda bl_s
        cmp bl_o,x
        bcc @open               ; the level has not been going long enough for this delay, so it is still open
        lda bl_o,x
        cmp #BLADE_LEN
        bcc @mod
        sbc #BLADE_LEN          ; 30 and 35 tenths wrap once
@mod:   sta tmp
        lda bl_h
        sec
        sbc tmp
        bcs @got
        adc #BLADE_LEN
        jmp @got
@open:  lda #0
@got:   sta tmp
        ldy #0
@cell:  sty bl_a
        lda tmp
        asl a
        asl a
        asl a
        sec
        sbc tmp                 ; phase * 7 (BLADE_W)
        clc
        adc bl_a
        tax
        lda blade_pic,x
        pha
        ldx bl_i
        lda bl_c,x
        clc
        adc bl_a
        sta tmp2                ; column
        lda bl_r,x
        tax
        lda row_lo,x
        clc
        adc tmp2
        sta ptr
        lda row_hi,x
        adc #0
        sta ptr+1
        pla
        ldy #0
        sta (ptr),y
        ldy bl_a
        iny
        cpy #BLADE_W
        bcc @cell
        ldx bl_i
        inx
        cpx bl_n
        bcc @one
@rts:   rts

; A is how far he fell (pixels) and he is down. C set if a blade hazard lay in his column, in a row between where the fall
; began and where his feet are now: he fell through it, and that landing is safe from any height.
through_blades:
        sta tmp
        lda py
        sec
        sbc tmp
        clc
        adc #15
        lsr a
        lsr a
        lsr a
        sta tmp                 ; the row his feet were in when it began
        lda py
        clc
        adc #15
        lsr a
        lsr a
        lsr a
        sta tmp2                ; and the row they are in now
        lda px
        clc
        adc #2
        lsr a
        lsr a
        sta tcx                 ; his column
        ldx bl_n
@next:  dex
        bmi @no
        lda bl_r,x
        cmp tmp
        bcc @next               ; the hazard is above where he started
        cmp tmp2
        beq @row
        bcs @next               ; or below where he landed
@row:   lda tcx
        sec
        sbc bl_c,x
        bcc @next               ; left of it
        cmp #BLADE_W
        bcs @next               ; right of it
        sec
        rts
@no:    clc
        rts

; C set if a blade tile overlaps his body. get_tile spends X, so the probe index is kept on the stack.
blade_hit:
        ldx #0
@h:     txa
        pha
        lda px
        sta tx
        lda py
        clc
        adc blade_dy,x
        sta ty
        jsr get_tile
        cmp #T_BLADE
        beq @yes
        pla
        tax
        pha
        lda px
        clc
        adc #3
        sta tx
        lda py
        clc
        adc blade_dy,x
        sta ty
        jsr get_tile
        cmp #T_BLADE
        beq @yes
        pla
        tax
        inx
        cpx #2
        bcc @h
        clc
        rts
@yes:   pla
        sec
        rts

blade_dy:
        .byte 8, 15

; ---------------------------------------------------------------------------
; Pegs (Player 1 and 2): each sweeps along its block, pausing at the ends, and carries along any
; player it overlaps from behind. Jump over it, or leave by a ladder.
load_pegs:
        ldx lvlidx
        lda level_pg_lo,x
        sta ptr
        lda level_pg_hi,x
        sta ptr+1
        lda #0
        sta HPOSP1
        sta HPOSP1+1
        ldy #0
        lda (ptr),y
        sta pg_n
        beq @rts
        iny
        ldx #0
@peg:   lda (ptr),y
        sta pg_x,x
        iny
        lda (ptr),y
        sta pg_y,x
        iny
        lda (ptr),y
        sta pg_min,x
        iny
        lda (ptr),y
        sta pg_max,x
        iny
        lda (ptr),y
        sta pg_dir,x
        iny
        lda (ptr),y
        sta pg_kind,x
        iny
        lda #0
        sta lz_t,x
        lda #PEG_WAIT
        sta pg_wait,x
        inx
        cpx pg_n
        bcc @peg
        ldx #7                  ; glyph 127 is the bolt (one row); the level wipe borrows it for the bubble
        lda #0
@zg:    sta CHARSET_ADDR + 127 * 8,x
        dex
        bpl @zg
        ldx #0                  ; draw the peg shapes (a peg's picture depends on its direction)
@draw:  stx pg_i
        txa
        clc
        adc #>(PM0Y + $100)
        sta ptr+1
        lda #<(PM0Y + $100)
        sta ptr
        ldy pg_y,x
        ldx #0
@s:     lda peg_shape,x
        sta (ptr),y
        iny
        inx
        cpx #8
        bcc @s
        ldx pg_i
        lda pg_x,x
        clc
        adc #48
        sta HPOSP1,x
        jsr peg_face
        inx
        cpx pg_n
        bcc @draw
@rts:   rts

update_pegs:
        lda pg_n
        beq @rts
        inc gtick
        ldx #0
@peg:   lda pg_wait,x
        beq @mv
        dec pg_wait,x
        lda pg_wait,x
        and #$7F
        bne @push               ; still resting, still facing the way it arrived
        lda pg_wait,x
        bne @turn               ; bit 7: this rest ends in a turn, before it steps off
        jmp @push
@mv:    lda gtick               ; half a pixel per frame
        and #1
        bne @push
        jsr peg_blocked         ; a platform that has shrunk under it since the last step: rest here instead
        bcs @end
        lda pg_x,x
        clc
        adc pg_dir,x
        sta pg_x,x
        jsr peg_blocked
        bcc @push
@end:   lda #(PEG_WAIT | $80)   ; rest, still facing the way it arrived. Bit 7: turn when the rest ends
        sta pg_wait,x
        jsr peg_push            ; (one last push the way it was going, so that whoever is ahead of it at the end of
                                ; the platform is carried off the end and not left on its last pixel)
        jmp @push
@turn:  lda #0                  ; the rest is over: face the other way, then the next step moves that way
        sta pg_wait,x           ; (unless the platform has grown past this end during the rest: then straight on)
        jsr peg_blocked
        bcc @push
        lda pg_dir,x
        eor #$FE                ; 1 <-> $FF
        sta pg_dir,x
        jsr peg_face
@push:  lda pg_x,x
        clc
        adc #48
        sta HPOSP1,x
        jsr peg_push
        inx
        cpx pg_n
        bcc @peg
@rts:   sec                     ; play: a peg that has him in its line may start a burst
        jmp laser_tick

; A peg walks the platform as it is now, not as it was when the level began: a block that explodes or vanishes, or a
; sliding platform that moves away, shortens the patrol, and one that slides up to it lengthens it. On every tile
; boundary the peg looks at the column ahead; that column ends the run if its row has a solid in it (a wall) or there is
; nothing to stand on under it. The floor is any tile you can put in a map except an item and the exit door: solid,
; one-way, a ladder, a spike, a chute or a blade (an empty space, an item, the door, a bomb's flash and a laser bolt are
; not). The screen edge ends it too. (pg_min and pg_max are only where the level starts it and the editor draws it.)
; Carry set: blocked (rest, then turn). X is the peg and comes back unchanged.
peg_blocked:
        lda pg_x,x
        and #3
        bne @no                 ; between two columns: it has already decided to cross
        lda pg_x,x
        lsr a
        lsr a                   ; its column (the shifted-out bits were 0: carry is clear)
        ldy pg_dir,x
        bmi @l
        adc #1
        bne @c
@l:     sec
        sbc #1
@c:     sta tmp
        cmp #40
        bcs @yes                ; off the screen (the column before 0 is $FF)
        lda pg_y,x
        lsr a
        lsr a
        lsr a
        tay                     ; its row
        lda row_lo,y
        sta ptr
        lda row_hi,y
        sta ptr+1
        ldy tmp
        lda (ptr),y
        tay
        lda tile_flags,y
        lsr a
        bcs @yes                ; a solid in the way
        lda ptr                 ; the row under it
        clc
        adc #40
        sta ptr
        bcc @f
        inc ptr+1
@f:     ldy tmp
        lda (ptr),y
        tay
        lda tile_flags,y
        and #3                  ; solid or one-way
        bne @no
        lda tile_canon,y
        cmp #T_LADDER
        beq @no
        cmp #T_SPIKE
        beq @no
        cmp #T_SLIDE_R
        beq @no
        cmp #T_SLIDE_L
        beq @no
        cmp #T_BLADE
        beq @no
@yes:   sec
        rts
@no:    clc
        rts

; Push the player along if peg X is beside his feet and the player is ahead of the peg. The push carries him clear of
; the peg in one go (up to 4 pixels, the peg is 4 wide), so a belt or ice dragging him back (up to 2 pixels a frame) never
; wins, and whatever is in the platform - a step, a spike, a ladder, a chute, any kind of tile - does not slow it: only
; a solid beside him (walking into it, as ever) stops him, and the peg's run ends at such a solid. So he is carried, a
; peg's width ahead of it, to the end of the platform and off it. What is under his feet on the way still applies as
; usual (a spike under him still kills): he is pushed over it, not made immune.
peg_push:
        lda px                  ; overlap in x ...
        clc
        adc #3
        cmp pg_x,x
        bcc @no
        lda pg_x,x
        clc
        adc #3
        cmp px
        bcc @no
        lda py                  ; ... and in y
        clc
        adc #15
        cmp pg_y,x
        bcc @no
        lda pg_y,x
        clc
        adc #7
        sta tmp
        lda py
        clc
        adc #15
        cmp tmp
        beq @hit
        bcs @no                 ; his feet are below the peg: a peg on the block above does not touch him
@hit:   stx pg_i
        lda #4
        sta pg_k
        lda pg_dir,x
        bmi @left
@r:     lda px                  ; moving right: only while the player is not behind the peg ...
        cmp pg_x,x
        bcc @done
        lda pg_x,x
        clc
        adc #3
        cmp px
        bcc @done               ; ... and still touches it
        jsr push_right
        ldx pg_i
        dec pg_k
        bne @r
        beq @done
@left:  lda px
        cmp pg_x,x
        beq @pl
        bcs @done
@pl:    lda px
        clc
        adc #3
        cmp pg_x,x
        bcc @done               ; clear of the peg
        jsr push_left
        ldx pg_i
        dec pg_k
        bne @left
@done:  ldx pg_i
@no:    rts

; A peg's art faces left (its face is the outer column with the one blank pixel), and that picture is the one it keeps
; while it points left. Pointing right, the right three columns of that cell turn over in place (the towel stays in
; its own cell), and the picture changes when it turns, before the step in the new direction. Every peg does this.
; X is the peg and comes back unchanged.
peg_face:
        stx pg_i
        lda pg_dir,x
        and #$80
        sta tmp                     ; $80 = left, the drawn shape; 0 = right, mirrored
        txa
        clc
        adc #>(PM0Y + $100)
        sta ptr+1
        lda #<(PM0Y + $100)
        sta ptr
        ldy pg_y,x
        ldx #0
@s:     lda tmp
        bne @n
        lda peg_shape_r,x
        jmp @w
@n:     lda peg_shape,x
@w:     sta (ptr),y
        iny
        inx
        cpx #8
        bcc @s
        ldx pg_i
        rts

; Carry into here is the "may start a burst" flag (set in play, clear while he is dying). A burst is a fifth of a
; second. It starts when a laser peg is moving toward him and his body crosses any of the peg's eight lines, and it
; does not start again until that stops being true.
laser_tick:
        lda #0
        rol a
        sta lz_arm
        lda pg_n
        beq @rts
        jsr laser_clear
        ldx #0
@peg:   cpx pg_n
        bcs @rts
        lda pg_kind,x
        beq @next
        jsr laser_one
@next:  inx
        jmp @peg
@rts:   rts

laser_clear:
        ldx #0
@p:     cpx pg_n
        bcs @g
        lda pg_kind,x
        beq @n
        lda pg_y,x
        lsr a
        lsr a
        lsr a
        tay
        lda #PAL_ICE
        sta pal3,y
        jsr laser_wipe
@n:     inx
        jmp @p
@g:     lda #0
        sta CHARSET_ADDR + 127 * 8 + 2
        rts

; Y = row. Rub out last frame's bolt on that row. X comes back.
laser_wipe:
        stx pg_i
        tya
        tax
        lda row_lo,x
        sta ptr
        lda row_hi,x
        sta ptr+1
        lda #COLS
        sta tmp
@c:     ldy #0
        lda (ptr),y
        cmp #LASER_BYTE
        bne @k
        lda #0
        sta (ptr),y
@k:     inc ptr
        bne @same
        inc ptr+1
@same:  dec tmp
        bne @c
        ldx pg_i
        rts

laser_one:
        stx pg_i
        jsr laser_aligned
        beq @on
        lda #0
        ldx pg_i
        sta lz_t,x
        rts
@on:    ldx pg_i
        lda lz_t,x
        and #$7F
        bne @paint
        lda lz_t,x
        bmi @rts                    ; already fired for this alignment
        lda lz_arm
        beq @rts
        jsr frames_fifth
        ldx pg_i
        ora #$80
        sta lz_t,x
@paint: jsr laser_paint
        ldx pg_i
        lda lz_t,x
        and #$7F
        sec
        sbc #1
        beq @latch
        ora #$80
        sta lz_t,x
        rts
@latch: lda #$80
        sta lz_t,x
@rts:   rts

; Z set when peg X is moving toward the player and his body crosses the peg's eight lines.
laser_aligned:
        lda py
        clc
        adc #15
        cmp pg_y,x
        bcc @no
        lda pg_y,x
        clc
        adc #7
        cmp py
        bcc @no
        lda pg_wait,x
        bne @no
        lda pg_dir,x
        bmi @left
        lda px
        cmp pg_x,x
        bcc @no
        lda #0
        rts
@left:  lda pg_x,x
        cmp px
        bcc @no
        lda #0
        rts
@no:    lda #1
        rts

; A in the low bits: how many frames a fifth of a second is (10 at 50Hz, 12 at 60). X comes back.
frames_fifth:
        txa
        pha
        lda fps
        ldx #0
        sec
@d:     sbc #5
        bcc @t
        inx
        bcs @d
@t:     txa
        sta tmp
        pla
        tax
        lda tmp
        rts

; Draw peg pg_i's bolt from its column in the direction it is moving, until a playfield byte, and kill him if he
; and the bolt share a pixel. The bolt is glyph 127's third row, coloured red for that one scan line.
laser_paint:
        ldx pg_i
        lda pg_y,x
        lsr a
        lsr a
        lsr a
        sta pg_k
        tay
        lda #LASER_RED
        sta pal3,y
        lda #$FF
        sta CHARSET_ADDR + 127 * 8 + 2
        lda pg_x,x
        lsr a
        lsr a
        sta tmp
        lda pg_dir,x
        bmi @left
@right: lda tmp
        cmp #COLS
        bcs @rts
        jsr cell_blocks
        beq @rts
        jsr paint_cell
        inc tmp
        jmp @right
@left:  lda tmp
        cmp #COLS
        bcs @rts
        jsr cell_blocks
        beq @rts
        jsr paint_cell
        dec tmp
        lda tmp
        cmp #$FF
        bne @left
@rts:   rts

; Z set if the cell at column tmp, row pg_k is not empty. Leaves ptr on that cell.
cell_blocks:
        ldx pg_k
        lda row_lo,x
        clc
        adc tmp
        sta ptr
        lda row_hi,x
        adc #0
        sta ptr+1
        ldy #0
        lda (ptr),y
        beq @open
        lda #0
        rts
@open:  lda #1
        rts

paint_cell:
        lda #LASER_BYTE
        ldy #0
        sta (ptr),y
        lda tmp
        asl a
        asl a
        sta tmp2
        lda px
        clc
        adc #3
        cmp tmp2
        bcc @no
        lda tmp2
        clc
        adc #3
        cmp px
        bcc @no
        ldx pg_i
        lda pg_y,x
        clc
        adc #2
        cmp py
        bcc @no
        sta tmp2
        lda py
        clc
        adc #15
        cmp tmp2
        bcc @no
        jsr die
@no:    ldx pg_i
        rts

; ---------------------------------------------------------------------------
; Conveyor belts: one bright pixel marches across each belt tile (right or left, at the belt's own
; pace), by rewriting two rows of the belt glyphs in the character set.
animate_belts:
        ldx #7
@k:     lda RTCLOK+2
        and conv_mask,x
        bne @next
        lda conv_dir,x
        bne @left
        inc cph,x
        jmp @draw
@left:  dec cph,x
@draw:  lda cph,x
        and #3
        tay
        lda belt_pat,y
        pha
        txa
        asl a
        asl a
        asl a
        tay
        pla
        sta CONV_GLYPHS,y       ; the belt, and its left, right and both-ends caps (ids 72-95)
        sta CONV_GLYPHS+1,y
        sta CONV_GLYPHS+64,y
        sta CONV_GLYPHS+65,y
        sta CONV_GLYPHS+128,y
        sta CONV_GLYPHS+129,y
        sta CONV_GLYPHS+192,y
        sta CONV_GLYPHS+193,y
@next:  dex
        bpl @k
        rts

; ---------------------------------------------------------------------------
; Chutes: a screw thread that turns. The thread is 16 rows tall (assets/tiles.txt: a chute tile and its twin, which
; the level puts on every second screen row, so a stack of chutes is one unbroken thread). Every second frame the
; 16 rows (helix_r / helix_l, each twice over) are written into the glyphs one row further along: the plain tile
; gets the 8 rows from the phase on, its twin the next 8. The down chute's (T_SLIDE_R) phase counts down, so its thread
; travels down the stack; the up chute's (T_SLIDE_L) counts up, so its thread travels up.
animate_chutes:
        lda RTCLOK+2
        lsr a
        bcs @done               ; odd frame: nothing to do
        and #15
        sta tmp                 ; the up chute's phase
        eor #15
        tax                     ; the down chute's
        ldy #0
@rowr:  lda helix_r,x
        sta CHUTE_R_A,y
        lda helix_r+8,x
        sta CHUTE_R_B,y
        inx
        iny
        cpy #8
        bne @rowr
        ldx tmp
        ldy #0
@rowl:  lda helix_l,x
        sta CHUTE_L_A,y
        lda helix_l+8,x
        sta CHUTE_L_B,y
        inx
        iny
        cpy #8
        bne @rowl
@done:  rts

; ---------------------------------------------------------------------------
; The AI that plays in attract mode. It produces the same joy bits a person would.
;
;   - It picks the item that is cheapest to reach (columns apart + 8 per row apart, so items on
;     the floor it stands on come first), remembers it, and picks again when it is gone.
;   - On the floor of the item it walks to it. On another floor it walks to the nearest ladder
;     that leads that way (a ladder tile in the row above its feet to go up, under its feet to
;     go down), aligns with it, and climbs.
;   - It jumps spikes (seen 7 pixels ahead) and gaps (when the next step leaves nothing under it).
ai_input:
        lda #0
        sta joy
        lda ai_have
        beq @pick
        jsr ai_valid            ; is the target still there?
        bcs @go
@pick:  jsr ai_pick
        lda ai_have
        beq @rts
@go:    lda state
        cmp #S_CLIMB
        bne @notc
        jmp ai_climb
@notc:  cmp #S_AIR
        bne @ground
        jmp ai_air
@ground:
        jmp ai_ground
@rts:   rts

; C set if the AI's target is still there. A target is an item or the open door (kind 0: the cell itself) or a
; platform tile with a dot in it (kind 1: the tile under the cell the AI stands in to eat it).
ai_valid:
        ldx ai_ir
        lda ai_kind
        beq @row
        inx
@row:   lda row_lo,x
        clc
        adc ai_ic
        sta ptr
        lda row_hi,x
        adc #0
        sta ptr+1
        ldy #0
        lda (ptr),y
        ldx ai_kind
        bne @dot
        cmp #T_ITEM
        beq @yes
        cmp #T_DOOR_BL
        bne @no
        lda door_open
        bne @yes
@no:    clc
        rts
@dot:   tax
        lda tile_flags,x
        and #F_DOT
        beq @no
@yes:   sec
        rts

; Choose the cheapest target on the screen: an item, a dot, or (once everything is collected) the open door.
; Cost = columns apart + 8 per row apart.
ai_pick:
        lda #0
        sta ai_have
        lda #255
        sta a_best
        lda px
        clc
        adc #2
        lsr a
        lsr a
        sta a_pc                ; player column
        lda py
        clc
        adc #8
        lsr a
        lsr a
        lsr a
        sta a_fp                ; player body row
        lda #1
        sta a_row
@row:   ldx a_row
        lda row_lo,x
        sta ptr
        lda row_hi,x
        sta ptr+1
        ldy #0
@col:   lda (ptr),y
        beq @next               ; empty (most cells)
        ldx #0                  ; kind 0: the cell is the target
        stx a_k
        cmp #T_ITEM
        beq @cand
        cmp #T_DOOR_BL
        bne @dotchk
        lda door_open           ; its bottom left tile, once it is there
        bne @cand
        beq @next
@dotchk:
        tax
        lda tile_flags,x
        and #F_DOT
        beq @next
        lda #1                  ; kind 1: stand in the cell above the dotted tile
        sta a_k
@cand:  lda a_row               ; the row the player stands in to get it
        sec
        sbc a_k
        sta a_tr
        tya                     ; |column - player column|
        sec
        sbc a_pc
        bcs @p
        eor #$FF
        adc #1
@p:     sta a_cost
        lda a_tr                ; 8 * |row - player row|
        sec
        sbc a_fp
        bcs @q
        eor #$FF
        adc #1
@q:     asl a
        asl a
        asl a
        clc
        adc a_cost
        bcc @cmp
        lda #254
@cmp:   cmp a_best
        bcs @next
        sta a_best
        sty ai_ic
        lda a_tr
        sta ai_ir
        lda a_k
        sta ai_kind
        lda #1
        sta ai_have
@next:  iny
        cpy #40
        bne @col
        inc a_row
        lda a_row
        cmp #24
        beq @done
        jmp @row
@done:  rts

; Find the ladder tile in row A nearest to column a_pc. C set and a_lc = its column when there is one.
ai_find_ladder:
        tax
        lda row_lo,x
        sta ptr
        lda row_hi,x
        sta ptr+1
        lda #$FF
        sta a_best
        ldy #0
@c:     lda (ptr),y
        cmp #T_LADDER
        bne @n
        tya
        sec
        sbc a_pc
        bcs @p
        eor #$FF
        adc #1
@p:     cmp a_best
        bcs @n
        sta a_best
        sty a_lc
@n:     iny
        cpy #40
        bne @c
        lda a_best
        cmp #$FF
        beq @none
        sec
        rts
@none:  clc
        rts

; Climbing: up or down depending on which floor the item is on.
ai_climb:
        lda py
        clc
        adc #SPR_H
        lsr a
        lsr a
        lsr a
        sta a_fp                ; floor row at the feet
        lda ai_ir
        clc
        adc #1                  ; floor row the item stands on
        cmp a_fp
        beq @hold
        bcc @up
        lda #JOY_DOWN
        bne @set
@up:    lda #JOY_UP
@set:   sta ai_vert
@hold:  lda ai_vert
        sta joy
        rts

; In the air: just keep heading for the goal.
ai_air:
        lda px
        cmp ai_goal
        beq @r
        bcc @right
        lda #JOY_LEFT
        sta joy
        rts
@right: lda #JOY_RIGHT
        sta joy
@r:     rts

; On the ground: work out the goal, walk towards it, jump what is in the way.
ai_ground:
        lda py
        clc
        adc #SPR_H
        lsr a
        lsr a
        lsr a
        sta a_fp                ; floor row at the feet
        lda ai_ir
        clc
        adc #1
        sta a_ft                ; floor row of the item
        lda px
        clc
        adc #2
        lsr a
        lsr a
        sta a_pc
        lda ai_ic               ; default goal: the item itself
        asl a
        asl a
        sta ai_goal
        lda #0
        sta ai_vert
        lda a_fp
        cmp a_ft
        beq @horiz              ; same floor
        bcc @below
        lda #JOY_UP             ; the item is higher: ladder in the row above the feet
        sta ai_vert
        lda a_fp
        sec
        sbc #1
        jmp @find
@below: lda #JOY_DOWN           ; lower: ladder top in the floor row
        sta ai_vert
        lda a_fp
@find:  jsr ai_find_ladder
        bcs @gotl
        lda #0
        sta ai_vert             ; no ladder here: head for the item anyway
        jmp @horiz
@gotl:  lda a_lc
        asl a
        asl a
        sta ai_goal
@horiz: lda px
        cmp ai_goal
        bne @notal
        jmp @aligned
@notal: bcs @goleft
        jmp @goright

@goleft:
        lda #JOY_LEFT           ; ---- walking left
        sta joy
        lda #8                  ; spike 8 pixels ahead on the way to the goal (and again 4 ahead, in case a
        sta a_k                 ; new target came up while it was passing)?
@lspk:  lda px
        sec
        sbc a_k
        sta tx
        lda py
        clc
        adc #15
        sta ty
        jsr get_tile
        ldx a_k
        cpx #4                  ; a step right in front of us (the near look only): jump up onto it
        bne @lns
        cmp #T_STAIR
        bne @lns
        jmp @jump
@lns:   cmp #T_SPIKE
        bne @lnxt
        lda tx
        and #$FC
        cmp ai_goal
        bcc @lnxt
        jmp @jump               ; the spike lies between us and the goal
@lnxt:  lda a_k
        cmp #4
        beq @lhole
        lda #4
        sta a_k
        bne @lspk               ; (always)
@lhole: lda px                  ; nothing to stand on after the next step?
        sec
        sbc #1
        sta tx
        lda py
        clc
        adc #SPR_H
        sta ty
        jsr tile_standable
        bcs @rts1
        lda px
        clc
        adc #2
        sta tx
        lda py
        clc
        adc #SPR_H
        sta ty
        jsr tile_standable
        bcs @rts1
        bcc @jump               ; (always)
@rts1:  rts

@goright:
        lda #JOY_RIGHT          ; ---- walking right
        sta joy
        lda #10                 ; spike 10 pixels ahead (and 6, as on the left)?
        sta a_k
@rspk:  lda px
        clc
        adc a_k
        sta tx
        lda py
        clc
        adc #15
        sta ty
        jsr get_tile
        ldx a_k
        cpx #6
        bne @rns
        cmp #T_STAIR
        bne @rns
        jmp @jump
@rns:   cmp #T_SPIKE
        bne @rnxt
        lda tx
        and #$FC
        cmp ai_goal
        bcs @rnxt
        jmp @jump
@rnxt:  lda a_k
        cmp #6
        beq @rhole
        lda #6
        sta a_k
        bne @rspk               ; (always)
@rhole: lda px
        clc
        adc #1
        sta tx
        lda py
        clc
        adc #SPR_H
        sta ty
        jsr tile_standable
        bcs @rts2
        lda px
        clc
        adc #4
        sta tx
        lda py
        clc
        adc #SPR_H
        sta ty
        jsr tile_standable
        bcs @rts2
@jump:  lda joy
        ora #JOY_FIRE
        sta joy
@rts2:  rts

@aligned:
        lda ai_vert             ; lined up with the ladder: climb
        sta joy
        rts

; ---------------------------------------------------------------------------
.ifdef CART
        .include "gen/levels_cart.inc"  ; the maps, one segment a ROM bank, and the level tables (RODATA, in RAM)
.elseif .defined(DISK)
        ; The disk's maps are not assembled into the program. Only the tables that say which maps there are, and where, are
        ; here, in RAM at $7800 (cfg/atari-disk.cfg): tools/lvpack.py (and the editor, in the page) fill them in with the maps of
        ; the levels the disk is made with, and put the maps in the free areas of memory. LEVEL_MAX is the most levels it can
        ; have; lvpack.py finds the tables and the size of one from the label file, in this order (the order of _tables in
        ; tools/build_assets.py) with wrap_tab last.
LEVEL_MAX = 32
        .segment "LVTAB"
level_lo:    .res LEVEL_MAX         ; where each map is
level_hi:    .res LEVEL_MAX
level_items: .res LEVEL_MAX         ; how many things to collect
level_pg_lo: .res LEVEL_MAX         ; its pegs, blades, sliding platforms, and buttons and falling parts
level_pg_hi: .res LEVEL_MAX
level_bl_lo: .res LEVEL_MAX
level_bl_hi: .res LEVEL_MAX
level_sl_lo: .res LEVEL_MAX
level_sl_hi: .res LEVEL_MAX
level_lk_lo: .res LEVEL_MAX
level_lk_hi: .res LEVEL_MAX
level_sx:    .res LEVEL_MAX         ; where he starts
level_sy:    .res LEVEL_MAX
wrap_tab:    .res 2                 ; how many maps there are, and how many of them a demo plays (at most DEMO_LEVELS)
        .export level_lo, level_hi, level_items, level_pg_lo, level_pg_hi, level_bl_lo, level_bl_hi, level_sl_lo, level_sl_hi   ; for the label file
        .export level_lk_lo, level_lk_hi, level_sx, level_sy, wrap_tab                                                          ; (tools/lvpack.py)
.else
        .segment "LEVELS"           ; the maps live at $0700 (free RAM: no DOS). They no longer fit beside the code.

        .include "gen/levels.inc"       ; the maps and the level tables (the ones that do not fit spill into LEVELS2, after the code)
.endif

        .segment "RODATA"

        .include "gen/sprites.inc"      ; defines SPR_COUNT and spr_frames
        .include "gen/fade.inc"         ; door_thr: when each pixel of the exit door shows (two steps a byte)
        .include "gen/dissolve.inc"     ; tp_mask: the teleport dissolve's masks
        .include "gen/helix.inc"        ; helix_r, helix_l: the thread of the chutes
        .include "gen/tileflags.inc"    ; tile_flags: bit 0 solid, bit 1 one-way

row_lo: .repeat 24, i
        .byte <(SCREEN + i * 40)
        .endrepeat
row_hi: .repeat 24, i
        .byte >(SCREEN + i * 40)
        .endrepeat

; One row per tenth of a second. The first 20 rows are the blades sitting open (2 seconds). Then the
; point of each wedge walks in, two pixels a tenth, they meet, and it walks back out. 0 is the gap.
; A wedge's tiles grow A (2 pixels), plain (4, pointed), C (6), E (full); the right one has the mirror frames.
blade_pic:
        .repeat 20
        .byte T_BLADE_A, 0, 0, 0, 0, 0, T_BLADE_B
        .endrepeat
        .byte T_BLADE, 0, 0, 0, 0, 0, T_BLADE_R
        .byte T_BLADE_C, T_BLADE_A, 0, 0, 0, T_BLADE_B, T_BLADE_D
        .byte T_BLADE_E, T_BLADE, 0, 0, 0, T_BLADE_R, T_BLADE_E
        .byte T_BLADE_E, T_BLADE_C, T_BLADE_A, 0, T_BLADE_B, T_BLADE_D, T_BLADE_E
        .byte T_BLADE_E, T_BLADE_E, T_BLADE, 0, T_BLADE_R, T_BLADE_E, T_BLADE_E
        .byte T_BLADE_E, T_BLADE_E, T_BLADE_C, T_BLADE_X, T_BLADE_D, T_BLADE_E, T_BLADE_E
        .byte T_BLADE_E, T_BLADE_E, T_BLADE, 0, T_BLADE_R, T_BLADE_E, T_BLADE_E
        .byte T_BLADE_E, T_BLADE_C, T_BLADE_A, 0, T_BLADE_B, T_BLADE_D, T_BLADE_E
        .byte T_BLADE_E, T_BLADE, 0, 0, 0, T_BLADE_R, T_BLADE_E
        .byte T_BLADE_C, T_BLADE_A, 0, 0, 0, T_BLADE_B, T_BLADE_D
        .byte T_BLADE, 0, 0, 0, 0, 0, T_BLADE_R
.assert * - blade_pic = BLADE_LEN * BLADE_W, error, "BLADE_LEN is the number of rows in blade_pic"

pow_lo: .byte <10000, <1000, <100, <10, <1
pow_hi: .byte >10000, >1000, >100, >10, >1

; Pixels the player rises on each frame of a jump (0 ends the rise).
jump_dy: .byte 3,3,2,3,3,3,3,3,2,2,2,2,1,1,1,0   ; 34 pixels: one tile higher than the old 26

; The trampoline's rubber band: the amplitude on each step of the animation (0 plain, 1..3 sag, 4 taut), $FF ends it:
; down, hold, back up, spring past plain (taut), a smaller sag, taut again, settled.
tramp_amp:  .byte 1,2,3,3,2,1,4,4,1,2,1,4,0,$FF
.assert * - tramp_amp = TR_STEPS + 1, error, "TR_STEPS is the length of tramp_amp"
; ... and the tile for each amplitude.
tramp_tile: .byte T_TRAMPOLINE, T_TRAMPOLINE_S1, T_TRAMPOLINE_S2, T_TRAMPOLINE_S3, T_TRAMPOLINE_TAUT

; Extra full-speed frames of a trampoline bounce to clear a surface k tiles up (index k, 1..BOUNCE_ROWS):
; the smallest n with 17 + 3n >= 8k + 8, i.e. ceil((8k - 9) / 3), at least 0.
bounce_n: .byte 0,0,3,5,8,11,13,16,19,21,24,27,29,32,35

; Lines he floats above his box (bob_at): 2 up to frame BOB_3, 3 up to BOB_2, 2 up to BOB_1, 1 up to BOB_BACK, then 2.
BOB_3    = 6
BOB_2    = 27
BOB_1    = 38
BOB_BACK = 59

; What the four voices were set to this frame (AUDF1, AUDC1, ... AUDC4). Staged here, then copied to the
; chip: those registers do not read back.
sndhw:  .byte 0, 0, 0, 0, 0, 0, 0, 0

; The dot. Two pure tones about a fifth apart. sndalt starts at 0 and flips before each dot, so the
; first dot plays the second byte (the high tick) and the next plays the first (the low tock): a row
; of them goes tick, tock, tick, tock. dot_lead is the front tone's volume per frame and dot_echo the
; answer on voice 2: silent until the tick has been heard, then the same pitch a step flat, quieter,
; dying away. A pure tone in this range, with that late flat repeat, is the short outer-space blip.
dot_pitch: .byte $2C, $1D
dot_lead:  .byte 8, 5, 2, 0, 0, 0
dot_echo:  .byte 0, 0, 4, 3, 1, 0
        .assert dot_echo - dot_lead = DOT_FRAMES, error, "the dot's front envelope must be DOT_FRAMES"
        .assert * - dot_echo = DOT_FRAMES, error, "the dot's echo envelope must be DOT_FRAMES"

; The item: a bubble popping. Six frames, eight bytes each, written straight to AUDF1..AUDC4.
; Voices 1 and 2 are pure tones an octave apart and they rise: the bubble, with a lower voice for
; body. The third frame starts a 4-bit crack; the fourth snaps the pitch up, the crack is loudest
; (the pop) and voice 4 rings a high pure tone that is all that is left at the end.
item_fx:
        .byte $34, $A8, $69, $A6, $00, $00, $00, $00
        .byte $22, $AB, $45, $A8, $00, $00, $00, $00
        .byte $14, $AD, $29, $A9, $02, $C8, $00, $00
        .byte $0A, $AC, $15, $A6, $03, $CE, $05, $AA
        .byte $08, $A5, $00, $00, $06, $C5, $09, $A6
        .byte $00, $00, $00, $00, $00, $00, $0C, $A2
        .assert * - item_fx = ITEM_FRAMES * 8, error, "the item sound must be ITEM_FRAMES frames of 8 bytes"

; The jump, and a trampoline bounce: the 8-bit boing, shortened. One pure tone on voice 1, the same
; rising sweep as that spring (about 400 Hz up to about 1100 Hz) packed into JUMP_FRAMES frames instead
; of the full second, fading as it climbs. The other voices stay quiet.
jump_fx:
        .byte $4D, $AC, $00, $00, $00, $00, $00, $00
        .byte $48, $AB, $00, $00, $00, $00, $00, $00
        .byte $42, $AA, $00, $00, $00, $00, $00, $00
        .byte $3D, $AA, $00, $00, $00, $00, $00, $00
        .byte $39, $A9, $00, $00, $00, $00, $00, $00
        .byte $34, $A8, $00, $00, $00, $00, $00, $00
        .byte $31, $A7, $00, $00, $00, $00, $00, $00
        .byte $2D, $A6, $00, $00, $00, $00, $00, $00
        .byte $2A, $A6, $00, $00, $00, $00, $00, $00
        .byte $26, $A5, $00, $00, $00, $00, $00, $00
        .byte $24, $A4, $00, $00, $00, $00, $00, $00
        .byte $21, $A3, $00, $00, $00, $00, $00, $00
        .byte $1E, $A2, $00, $00, $00, $00, $00, $00
        .byte $1C, $A1, $00, $00, $00, $00, $00, $00
        .assert * - jump_fx = JUMP_FRAMES * 8, error, "the jump sound must be JUMP_FRAMES frames of 8 bytes"

; A sliding platform: a heavy box shoved along a floor. Voice 1 is the grit (white noise), its pitch and loudness
; wandering from frame to frame the way a rough floor does. Voice 2 is the wood's low thrum (the 4-bit buzz at about
; 50 Hz). Voice 3 is the dull knock of the first shove and, at the end, of the box settling. Frames 0-1 are the
; shove, 2-9 the body (it repeats while the platform moves, its frames are uneven so the loop does not tick), 10-15
; the tail, fading as the platform comes to rest.
slide_fx:
        .byte $40, $87, $00, $00, $E0, $AA, $00, $00
        .byte $38, $86, $30, $C4, $E8, $A6, $00, $00
        .byte $34, $88, $30, $C5, $00, $00, $00, $00
        .byte $3C, $85, $34, $C3, $00, $00, $00, $00
        .byte $30, $89, $2E, $C6, $00, $00, $00, $00
        .byte $40, $84, $34, $C3, $00, $00, $00, $00
        .byte $36, $87, $30, $C5, $00, $00, $00, $00
        .byte $2C, $89, $2C, $C6, $00, $00, $00, $00
        .byte $3A, $85, $32, $C4, $00, $00, $00, $00
        .byte $32, $88, $2E, $C5, $00, $00, $00, $00
        .byte $44, $86, $36, $C4, $00, $00, $00, $00
        .byte $4C, $84, $3C, $C3, $F0, $A8, $00, $00
        .byte $50, $83, $00, $00, $F0, $A5, $00, $00
        .byte $58, $82, $00, $00, $00, $00, $00, $00
        .byte $60, $81, $00, $00, $00, $00, $00, $00
        .byte $68, $81, $00, $00, $00, $00, $00, $00
        .assert * - slide_fx = SLIDE_FRAMES * 8, error, "the scrape must be SLIDE_FRAMES frames of 8 bytes"

clear_notes: .byte $79,$5F,$4B,$3C

; A soap bubble for the level wipe (glyph 127): outline, white glint, hollow middle. Two blank rows sit under it.
bubble:  .byte $14,$69,$92,$82,$69,$14,$00,$00

; Belts, by tile id - 64: drift direction, drift speed (0 = accelerating), animation period - 1.
conv_dir:  .byte 0,0,0,0,1,1,1,1
conv_spd:  .byte 8,16,32,0,8,16,32,0
conv_mask: .byte 7,3,1,3,7,3,1,3
belt_pat:  .byte $EA,$BA,$AE,$AB        ; one bright pixel (3) in a row of 2s, in each of 4 places

; Ice, roller: acceleration per frame, friction per step, friction on frames where (count & mask) = 0.
slick_acc:   .byte 2,4          ; (a roller's is its length instead, see roller_len)
slick_fric:  .byte 1,2
slick_fmask: .byte 1,0

probe_dx:  .byte 2,0,3                  ; where under the feet to look: middle, left, right
; A bath towel: a folded top, a tucked middle, a stripe, and a fringe. It still sweeps the platform.
peg_shape: .byte $70,$70,$30,$70,$50,$70,$70,$50   ; the towel, in the peg's own cell (the right three columns)
peg_shape_r: .byte $70,$70,$60,$70,$50,$70,$70,$50   ; those three columns reversed in place: a peg moving right
nb_dc:     .byte $FF,1,0,0              ; the four neighbours of a block: left, right, up, down
nb_dr:     .byte 0,0,$FF,1
.ifndef DISK                    ; (the disk's is in RAM with its level tables)
wrap_tab:  .byte LEVEL_COUNT,DEMO_LEVELS
.endif

; Points (offset from px,py) that collect items.
pt_dx:  .byte 0,3,0,3,0,3
pt_dy:  .byte 3,3,8,8,13,13

spr_lo: .repeat SPR_COUNT, i
        .byte <(spr_frames + SPR_H * i)
        .endrepeat
spr_hi: .repeat SPR_COUNT, i
        .byte >(spr_frames + SPR_H * i)
        .endrepeat

mode_tab:
        .word mode_title, mode_play, mode_dying, mode_spawn, mode_clear, mode_over, mode_tele

str_score:   STR "SCORE"
str_level:   STR "LEVEL"
str_lives:   STR "LIVES"
str_demo:    STR "DEMO "
str_left:    STR "LEFT"
str_press:   STR "PRESS FIRE TO START"
str_press2:  STR "PRESS FIRE"
str_newhi:   STR "NEW HIGH SCORE"
str_hiscore: STR "HI-SCORE"
str_over:    STR "game over"
str_blank5:  BLANK 5
str_blank10: BLANK 10
str_blank19: BLANK 19

; How likely a platform tile is 0, 1, 2, 3 and 4 tiles from the edge of the game-over card (out of 256).
go_dust: .byte $F0, $C0, $90, $60, $30

; ---------------------------------------------------------------------------
; The picture is unpacked into this RAM at startup (see unpack_splash). The packed bytes are the PACK segment.
; splash_b is the second 4 KB block: ANTIC cannot cross a 4 KB boundary in the middle of a mode-E line.
        .segment "SPLASH"
splash: .res $1B90
splash_b = splash + $1000

        .segment "PACK"
        .include "gen/splash.inc"

; The display lists are filled by build_dlists. Keeping them out of the file is what shrinks the ROM; the bytes
; ANTIC reads are the same ones the file used to contain.
        .segment "DLIST"
dlist:       .res 32
dlist_title: .res 192

        .segment "CHARSET"
        .include "gen/charset.inc"

; The title song, loaded with the program: the player, then the module on the next page.
.ifdef CART
        .segment "SONGP"                ; the player is copied to RAM at start-up; the module stays in ROM (bank 1, at $A400)
        .assert * = $7800, error, "the stomper player is assembled for $7800 in the cartridge"
        .incbin "gen/stomper_player_cart.bin"
        .assert * = $7800 + $07D1, error, "the stomper player changed size"
        .segment "SONG"
        .incbin "gen/stomper_module.bin"
.else
        .segment "SONG"
        .assert * = $9C00, error, "the stomper player is assembled for $9C00"
        .incbin "gen/stomper_player.bin"
        .assert * = $9C00 + $07D1, error, "the stomper player changed size"
        .res $A400 - $9C00 - $07D1
        .incbin "gen/stomper_module.bin"
        .assert * <= $A800, error, "the song module has grown into the room the levels use above it (LEVELS_HI, $A800)"
.endif
