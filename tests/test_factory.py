"""Tests for the factory components: platforms, stairs, belts, ice and rollers, chutes (vertical lifts), bomb blocks,
vanishing blocks and pegs. Each one runs the real 6502 code in the emulator.

The tests build their own little arenas: they start a game, wipe the map above the bottom floor
(floor row 23, so a player standing on it has py = 168), and poke the tiles under test straight
into screen RAM. Requires atari800 and ``task build-test``.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_game import Base, decode, needs_emulator  # noqa: E402
from tools import build_assets as ba  # noqa: E402
from tools.headless import (  # noqa: E402
    AIR,
    CLEAR,
    CLEAR_FRAMES,
    DIE_FRAMES,
    DYING,
    FIRE,
    GROUND,
    LEFT,
    PLAY,
    RIDE,
    RIGHT,
    SPAWN,
    TELE,
    TELE_FRAMES,
    UP,
)

T = {m.group(1): int(m.group(2)) for m in re.finditer(r"^T_(\w+)\s*=\s*(\d+)", (ROOT / "src/gen/tiles.inc").read_text(), re.M)}
FLOOR_Y = 168  # py of a player standing on the bottom floor (tile row 23)
TILES = ba.parse_tiles(ROOT / "assets" / "tiles.txt")
PEG_WAIT = 40  # frames a peg rests at each end of its block


class Arena(Base):
    """A started game with an empty room above the floor."""

    def arena(self) -> None:
        g = self.g
        if g.mode == 0:  # still on the title screen (a test may build a second arena)
            g.start_game()
        for r in range(1, 23):
            g.put_tiles(1, r, [0] * 38)
        g.put_tiles(1, 23, [T["BRICK"]] * 38)
        # the level the arena sits in has pegs (a laser peg shoots at him along its row) and blades that redraw their rows
        # every frame: an empty room has neither, and a test that wants them pokes its own
        g.poke("pg_n", 0)
        g.poke("bl_n", 0)

    def stand(self, px: int, py: int = FLOOR_Y) -> None:
        g = self.g
        g.poke("px", px)
        g.poke("py", py)
        g.poke("state", GROUND)
        g.poke("fall", 0)
        g.poke("jumped", 0)
        g.poke("vx", 0)
        g.poke("vfrac", 0)

    def floor(self, col0: int, col1: int, tile: str) -> None:
        self.g.put_tiles(col0, 23, [T[tile]] * (col1 - col0 + 1))

    def goto(self, index: int) -> None:
        """Start a game and go straight to map ``index`` (0-based) the way the game itself does, via the clear screen."""
        g = self.start()
        g.poke("level", index)
        g.poke("lvlidx", index - 1)
        g.poke("mode", CLEAR)
        g.poke("mtimer", CLEAR_FRAMES - 1)
        g.step()
        self.assertEqual((g.mode, g.lvlidx), (SPAWN, index))
        g.run_until(lambda g: g.mode == PLAY, limit=100, every=1)

    def peg(self, i: int = 0) -> tuple[int, int, int]:
        """(x, direction, rest frames left) of peg ``i``."""
        g = self.g
        return g.bss("pg_x", 2)[i], g.bss("pg_dir", 2)[i], g.bss("pg_wait", 2)[i]

    def moved(self, frames: int, buttons: int = 0) -> int:
        before = self.g.px
        self.g.run(frames, buttons)
        return self.g.px - before


@needs_emulator
class OneWayPlatforms(Arena):
    def jump(self) -> None:
        self.g.step(FIRE)
        self.g.run(40)

    def test_you_can_jump_up_through_a_platform_and_land_on_it(self) -> None:
        self.arena()
        self.g.put_tiles(10, 21, [T["PLATFORM"]] * 5)  # top surface 16 pixels above the floor
        self.stand(44)
        self.jump()
        self.assertEqual((self.g.py, self.g.state), (FLOOR_Y - 16, GROUND))

    def highest(self, tile: str) -> int:
        """The smallest py reached by a standing jump under a block of ``tile`` at head height."""
        self.arena()
        self.g.put_tiles(10, 20, [T[tile]] * 5)
        self.stand(44)
        self.g.step(FIRE)
        best = self.g.py
        for _ in range(30):
            self.g.step()
            best = min(best, self.g.py)
        return best

    def test_neither_a_brick_block_nor_a_platform_over_your_head_stops_the_jump(self) -> None:
        self.assertEqual(self.highest("BRICK"), FLOOR_Y - 34, "went up through it: no head bump any more")
        self.assertEqual(self.highest("PLATFORM"), FLOOR_Y - 34, "went up through it")

    def test_you_can_walk_through_a_platform_at_body_height(self) -> None:
        self.arena()
        self.g.put_tiles(10, 21, [T["PLATFORM"]] * 5)
        self.stand(30)
        self.assertEqual(self.moved(20, RIGHT), 20)
        self.assertEqual(self.g.py, FLOOR_Y)

    def test_you_can_walk_along_the_top_of_a_platform_and_off_the_end(self) -> None:
        self.arena()
        self.g.put_tiles(10, 21, [T["PLATFORM"]] * 5)
        self.stand(44, FLOOR_Y - 16)
        self.g.run(10, RIGHT)
        self.assertEqual((self.g.py, self.g.state), (FLOOR_Y - 16, GROUND))
        self.g.run(30, RIGHT)  # walks off the right end (column 14 ends at pixel 60) and drops
        self.assertEqual(self.g.py, FLOOR_Y)


@needs_emulator
class ItemsAtHisLevel(Arena):
    """An item is collected only at HIS level: it must be in the row his feet are in (py+13) and he must not be rising
    (jumping up, hopping out of a chute, riding up). Walking or jumping up under it does not take it."""

    ITEM_ROW_FEET = 22  # on the floor (py = 168) his body is rows 21 (head) and 22 (feet)

    def setUp(self) -> None:
        super().setUp()
        self.arena()
        self.g.poke("left", 9)  # never the last one: the door must not open

    def test_walking_under_an_item_at_head_height_does_not_collect_it(self) -> None:
        g = self.g
        g.put_tiles(10, 21, [T["ITEM"]])
        self.stand(30)
        g.run(40, RIGHT)  # right through its column (pixels 40-43)
        self.assertGreater(g.px, 50)
        self.assertEqual((g.left, g.score16), (9, 0))
        self.assertEqual(g.tile(10, 21), T["ITEM"], "still there")

    def test_walking_into_an_item_at_his_level_collects_it(self) -> None:
        g = self.g
        g.put_tiles(10, self.ITEM_ROW_FEET, [T["ITEM"]])
        self.stand(30)
        g.run(40, RIGHT)
        self.assertEqual((g.left, g.score16), (8, 10))
        self.assertEqual(g.tile(10, self.ITEM_ROW_FEET), T["EMPTY"])

    def test_jumping_up_under_an_item_does_not_collect_it_but_standing_at_its_level_does(self) -> None:
        g = self.g
        g.put_tiles(10, 20, [T["PLATFORM"]] * 5)  # a ledge 3 tiles up (reached by the jump) ...
        g.put_tiles(12, 19, [T["ITEM"]])  # ... with an item on it (tile column 12 = pixels 48-51)
        self.stand(48)
        g.step(FIRE)
        while g.state == AIR and g.jt != 0xFF:  # the whole rise, through the head row, the body row ...
            self.assertEqual((g.left, g.score16), (9, 0), f"nothing collected while rising (py {g.py})")
            g.step()
        self.assertLess(g.py, FLOOR_Y - 20, "he did rise")
        g.run(40)  # ... then the fall onto the ledge: now his feet are at the item's level
        self.assertEqual((g.py, g.state), (FLOOR_Y - 24, GROUND))
        self.assertEqual((g.left, g.score16), (8, 10), "collected when he is on its level")

    def test_an_item_above_the_ledge_head_row_is_not_collected_by_standing_on_the_ledge(self) -> None:
        g = self.g
        g.put_tiles(10, 20, [T["PLATFORM"]] * 5)
        g.put_tiles(12, 18, [T["ITEM"]])  # two tiles above the ledge: at his head, not his feet
        self.stand(48, FLOOR_Y - 24)
        g.run(30)
        self.assertEqual((g.left, g.score16), (9, 0))

    def test_falling_past_an_item_at_feet_level_collects_it(self) -> None:
        g = self.g
        g.put_tiles(12, 16, [T["ITEM"]])
        self.stand(48, 112)  # (a fall of 56 pixels: 7 tiles, the longest that still lands)
        g.poke("state", AIR)
        g.poke("jt", 0xFF)
        g.run(50)  # drops 2 pixels a frame down to the floor (34 frames)
        self.assertEqual((g.py, g.state), (FLOOR_Y, GROUND))
        self.assertEqual((g.left, g.score16), (8, 10))


@needs_emulator
class Stairs(Arena):
    """Steps are thin ledges: you walk straight past them and jump up onto them."""

    def build(self) -> None:
        self.arena()
        for col, row in ((12, 22), (13, 21), (14, 20)):
            self.g.put_tiles(col, row, [T["STAIR"]])

    def test_you_walk_straight_past_a_step(self) -> None:
        g = self.g
        self.build()
        self.stand(36)
        g.run(40, RIGHT)
        self.assertGreater(g.px, 60)
        self.assertEqual((g.py, g.state), (FLOOR_Y, GROUND), "not carried up it")

    def test_you_jump_up_through_a_step_and_land_on_it(self) -> None:
        g = self.g
        self.build()
        self.stand(48)  # under the first step (column 12)
        g.step(FIRE)
        g.run_until(lambda g: g.state == GROUND, limit=60, every=1)
        self.assertEqual((g.px, g.py), (48, FLOOR_Y - 8))

    def test_a_step_is_walked_off_at_its_end(self) -> None:
        g = self.g
        self.build()
        self.stand(48, FLOOR_Y - 8)  # on the first step
        g.run(40, LEFT)
        self.assertEqual((g.py, g.state), (FLOOR_Y, GROUND), "dropped to the floor")

    def test_a_flight_of_steps_is_climbed_by_jumping(self) -> None:
        g = self.g
        self.build()
        self.stand(50, FLOOR_Y - 8)  # on the first step, at its right hand end
        g.step(FIRE)
        g.run(6)  # rising straight up, through the second step, which is beside him
        while g.px < 53:
            g.step(RIGHT)
        g.run_until(lambda g: g.state == GROUND, limit=60, every=1)
        self.assertIn(g.py, (FLOOR_Y - 16, FLOOR_Y - 24), "up on the second or third step")

    def test_a_step_does_not_hold_you_up_when_you_bump_into_it_in_the_air(self) -> None:
        g = self.g
        self.build()
        g.poke("px", 44)
        g.poke("py", 164)  # beside the first step, rising
        g.poke("state", AIR)
        g.poke("jt", 0)
        g.step(RIGHT)
        self.assertEqual(g.px, 45, "it is not solid")


@needs_emulator
class Belts(Arena):
    def on_belt(self, tile: str, start: int, frames: int = 20, buttons: int = 0) -> int:
        self.arena()
        self.floor(8, 38, tile)
        self.stand(start)
        return self.moved(frames, buttons)

    def test_belt_speeds_to_the_right(self) -> None:
        self.assertEqual(self.on_belt("CONV_R_SLOW", 60), 10)
        self.assertEqual(self.on_belt("CONV_R", 60), 20)
        self.assertEqual(self.on_belt("CONV_R_FAST", 60), 40)

    def test_belt_speeds_to_the_left(self) -> None:
        self.assertEqual(self.on_belt("CONV_L_SLOW", 100), -10)
        self.assertEqual(self.on_belt("CONV_L", 100), -20)
        self.assertEqual(self.on_belt("CONV_L_FAST", 100), -40)

    def test_walking_with_a_belt_adds_its_speed_to_yours(self) -> None:
        self.assertEqual(self.on_belt("CONV_R", 60, buttons=RIGHT), 40)
        self.assertEqual(self.on_belt("CONV_L", 100, buttons=LEFT), -40)

    def test_walking_against_a_belt_is_slowed_by_it_not_stopped(self) -> None:
        # a pixel a frame, less 3/8 of the belt's speed: 20 frames of a normal belt cost 7 or 8 pixels
        self.assertIn(self.on_belt("CONV_R", 100, buttons=LEFT), (-12, -13))
        self.assertIn(self.on_belt("CONV_L", 60, buttons=RIGHT), (12, 13))
        fast = self.on_belt("CONV_R_FAST", 100, buttons=LEFT)  # 3/8 of two pixels a frame: a quarter of a pixel net
        self.assertIn(fast, (-5, -6, -4))

    def test_you_can_walk_onto_and_across_a_fast_belt_turning_against_you(self) -> None:
        g = self.g
        self.arena()
        self.floor(20, 29, "CONV_R_FAST")
        self.stand(130)
        g.run(260, LEFT)
        self.assertLess(g.px, 20 * 4 - 2, "right across it, off its far end")
        self.arena()
        self.floor(20, 29, "CONV_L_FAST")
        self.stand(40)
        g.run(260, RIGHT)
        self.assertGreater(g.px, 30 * 4 + 2)

    def test_an_accelerating_belt_gets_faster(self) -> None:
        self.arena()
        self.floor(1, 38, "CONV_R_ACC")
        self.stand(8)
        first = self.moved(20)
        self.g.run(20)
        self.assertGreaterEqual(self.g.cacc, 4 + 40 // 4 - 1)
        later = self.moved(20)
        self.assertGreater(later, 2 * first)
        self.assertLessEqual(self.g.cacc, 32)

    def test_leaving_an_accelerating_belt_resets_it(self) -> None:
        self.arena()
        self.floor(20, 30, "CONV_R_ACC")
        self.stand(100)
        self.g.run(10)
        self.assertGreater(self.g.cacc, 4, "speeding up on the belt")
        self.g.run_until(lambda g: g.px >= 122, limit=200, every=1)  # the middle of the feet is off the belt
        self.g.run(3)
        self.assertEqual(self.g.cacc, 4)

    def test_a_belt_does_not_move_you_in_the_air(self) -> None:
        self.arena()
        self.floor(8, 38, "CONV_R_FAST")
        self.stand(60)
        self.g.step(FIRE)
        self.assertEqual(self.g.state, AIR)
        before = self.g.px
        self.g.run(10)
        self.assertEqual(self.g.px, before)

    def test_a_belt_cannot_push_you_through_a_wall(self) -> None:
        self.arena()
        self.floor(8, 38, "CONV_R_FAST")
        self.g.put_tiles(20, 21, [T["BRICK"]] * 2)
        self.g.put_tiles(20, 22, [T["BRICK"]] * 2)
        self.stand(60)
        self.g.run(60)
        self.assertEqual(self.g.px, 20 * 4 - 4)

    def test_belt_art_runs_in_the_direction_of_the_belt(self) -> None:
        g = self.g  # on the title screen: the belts animate in every mode
        base = 0x6000 + T["CONV_R"] * 8
        right, left = [], []
        for _ in range(24):
            g.idle()
            page = g.mem(0x6200, 256)
            right.append(page[T["CONV_R"] * 8 - 0x200])
            left.append(page[T["CONV_L"] * 8 - 0x200])
        self.assertEqual(base, 0x6208)
        self.assertEqual(set(right), {0xEA, 0xBA, 0xAE, 0xAB})
        self.assertEqual(set(left), {0xEA, 0xBA, 0xAE, 0xAB})

        def changes(seq):
            return [(a, b) for a, b in zip(seq, seq[1:]) if a != b]

        self.assertIn((0xEA, 0xBA), changes(right))  # right: the bright pixel moves 1 -> 2 -> 3 -> 4 along the tile
        self.assertNotIn((0xEA, 0xAB), changes(right))
        self.assertIn((0xEA, 0xAB), changes(left))  # left: the other way round
        self.assertNotIn((0xEA, 0xBA), changes(left))


@needs_emulator
class Slick(Arena):
    def glide(self, tile: str, run: int = 12) -> int:
        """Walk right for ``run`` frames, let go, and report how far you slide."""
        self.arena()
        self.floor(1, 38, tile)
        self.stand(20)
        self.g.run(run, RIGHT)
        at_release = self.g.px
        self.g.run(80)
        return self.g.px - at_release

    def test_ordinary_floor_stops_you_at_once(self) -> None:
        self.assertEqual(self.glide("BRICK"), 0)

    def test_a_roller_picks_you_up_faster_the_longer_it_is(self) -> None:
        g = self.g
        for n in (1, 2, 4, 8, 12):
            self.arena()
            g.put_tiles(10, 23, [T["ROLLER"]] * n)
            self.stand(40)
            g.step(RIGHT)
            self.assertEqual(g.vx, min(n, 8), f"a roller {n} long")

    def test_ice_and_rollers_make_you_slide(self) -> None:
        ice, roller = self.glide("ICE"), self.glide("ROLLER")
        self.assertGreater(roller, 3)
        self.assertGreater(ice, roller + 5, "ice is the more slippery of the two")

    def test_you_build_up_speed_gradually(self) -> None:
        self.arena()
        self.floor(1, 38, "ICE")
        self.stand(20)
        positions = []
        for _ in range(30):
            self.g.step(RIGHT)
            positions.append(self.g.px)
        steps = [b - a for a, b in zip(positions, positions[1:])]
        self.assertEqual(positions[0], 20, "no movement on the first frame")
        self.assertLessEqual(sum(steps[:6]), 3)
        self.assertGreaterEqual(sum(steps[-6:]), 6)
        self.assertLessEqual(max(steps), 2)

    def test_turning_round_takes_a_while(self) -> None:
        g = self.g
        self.arena()
        self.floor(1, 38, "ICE")
        self.stand(20)
        g.run(14, RIGHT)
        at_turn = g.px
        g.run(4, LEFT)
        self.assertGreater(g.px, at_turn, "still sliding right")
        g.run(60, LEFT)
        self.assertLess(g.px, at_turn)

    def test_sliding_into_a_wall_stops_you(self) -> None:
        g = self.g
        self.arena()
        self.floor(1, 38, "ICE")
        g.put_tiles(20, 21, [T["BRICK"]] * 2)
        g.put_tiles(20, 22, [T["BRICK"]] * 2)
        self.stand(60)
        g.run(40, RIGHT)
        self.assertEqual(g.px, 20 * 4 - 4)
        self.assertLessEqual(g.vx, 2, "the wall takes all your speed")

    def test_ice_is_solid_and_you_can_stand_and_jump_on_it(self) -> None:
        g = self.g
        self.arena()
        self.floor(1, 38, "ICE")
        self.stand(60)
        g.run(3)
        self.assertEqual((g.py, g.state), (FLOOR_Y, GROUND))
        g.step(FIRE)
        self.assertEqual(g.state, AIR)
        g.run(40)
        self.assertEqual((g.py, g.state), (FLOOR_Y, GROUND))

    def test_the_slide_ends_at_the_edge_of_the_ice(self) -> None:
        g = self.g
        self.arena()
        self.floor(1, 38, "BRICK")
        self.floor(5, 12, "ICE")
        self.stand(24)
        g.run(15, RIGHT)
        g.run(80)
        px = g.px
        g.run(20)
        self.assertEqual(g.px, px, "came to rest")


@needs_emulator
class Chutes(Arena):
    """Chutes are vertical lifts: only walking into one catches you, and then you are carried to its end."""

    def test_walking_into_a_down_chute_carries_you_to_the_bottom(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(5, 12, [T["BRICK"]] * 5)  # a platform whose gap is filled by the chute (column 10, rows 12-16)
        for r in range(12, 17):
            g.put_tiles(10, r, [T["SLIDE_R_B" if r % 2 else "SLIDE_R"]])
        self.stand(24, 80)
        g.run_until(lambda g: g.state == RIDE, limit=40, buttons=RIGHT, every=1)
        self.assertEqual(g.px, 40, "snapped to the chute's column")
        rode, py0 = 0, g.py
        while g.state == RIDE and rode < 60:
            g.step(LEFT)  # the joystick is ignored while riding
            rode += 1
            self.assertEqual(g.px, 40)
        self.assertGreaterEqual(g.py - py0, 2 * (rode - 1), "2 pixels a frame down")
        self.assertEqual(g.state, AIR, "released below the last tile")
        g.run_until(lambda g: g.state == GROUND, limit=60, every=1)
        self.assertEqual((g.px, g.py), (40, FLOOR_Y))

    def test_an_up_chute_carries_you_to_its_top_and_you_hop_out_beside_it(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(11, 18, [T["BRICK"]] * 7)  # a platform level with the top of the chute (column 10, rows 18-22)
        for r in range(18, 23):
            g.put_tiles(10, r, [T["SLIDE_L_B" if r % 2 else "SLIDE_L"]])
        self.stand(24)
        g.run(30, RIGHT)
        self.assertEqual((g.state, g.py), (GROUND, FLOOR_Y), "walking through an up chute stays on the platform")
        self.assertGreater(g.px, 44)
        self.stand(24)
        g.run_until(lambda g: g.state == RIDE, limit=40, buttons=RIGHT | UP, every=1)
        self.assertEqual(g.px, 40)
        top = g.py
        while g.state == RIDE:
            g.step(LEFT)  # ignored
            top = min(top, g.py)
            self.assertEqual(g.px, 40)
        self.assertEqual(top, 128 + 2 * 0, "rode up until his feet were level with the top tile")
        self.assertEqual(g.state, AIR, "the hop out")
        g.run_until(lambda g: g.state == GROUND, limit=60, every=1)
        self.assertEqual(g.py, 128, "landed on the platform beside the top")
        self.assertGreaterEqual(g.px, 44)

    def test_a_down_chute_keeps_him_until_its_end(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(4, 6, [T["BRICK"]] * 6)
        for r in range(6, 17):  # ends within 7 tiles of the floor, however long the ride was
            g.put_tiles(10, r, [T["SLIDE_R_B" if r % 2 else "SLIDE_R"]])
        self.stand(24, 6 * 8 - 16)
        g.run_until(lambda g: g.state == RIDE, limit=40, buttons=RIGHT, every=1)
        while g.state == RIDE:
            px = g.px
            g.step(LEFT | FIRE)  # he cannot step off or jump out
            self.assertEqual(g.px, px)
        g.run_until(lambda g: g.state == GROUND, limit=80, every=1)
        self.assertEqual((g.py, g.state, g.deaths), (FLOOR_Y, GROUND, 0))
        self.arena()
        g.put_tiles(4, 6, [T["BRICK"]] * 6)
        for r in range(6, 11):  # the drop after this end is more than 7 tiles
            g.put_tiles(10, r, [T["SLIDE_R_B" if r % 2 else "SLIDE_R"]])
        self.stand(24, 6 * 8 - 16)
        g.run_until(lambda g: g.state == RIDE, limit=40, buttons=RIGHT, every=1)
        g.run_until(lambda g: g.mode == DYING or g.state == GROUND, limit=400, every=1)
        self.assertEqual(g.mode, DYING)

    def test_a_jump_down_counts_from_the_platform_he_left(self) -> None:
        g = self.g
        for row, dies in ((15, False), (16, True)):
            self.arena()
            g.put_tiles(4, 8, [T["BRICK"]] * 4)
            g.put_tiles(8, row, [T["BRICK"]] * 20)
            self.stand(24, 8 * 8 - 16)
            g.step(FIRE | RIGHT)
            for _ in range(120):
                if g.mode != PLAY or g.state == GROUND:
                    break
                g.step(0 if g.px >= 12 * 4 else RIGHT)
            self.assertEqual(g.deaths, int(dies), f"landing on row {row}")
            if not dies:
                self.assertEqual(g.py, row * 8 - 16)

    def test_shut_blades_kill_and_the_open_middle_does_not(self) -> None:
        g = self.g
        self.arena()
        g.run_until(lambda g: g.mode == PLAY, limit=80)
        g.put_tiles(8, 21, [T["BRICK"]] * 10)
        self.stand(13 * 4, 21 * 8 - 16)
        g.poke("bl_n", 1)
        g.poke_bytes(g.labels["bl_c"], [10])
        g.poke_bytes(g.labels["bl_r"], [20])
        g.poke_bytes(g.labels["bl_o"], [0])
        g.poke("bl_h", 0)
        g.poke("bl_f", 0)
        g.step(0)
        self.assertEqual(g.deaths, 0, "standing in the open middle")
        g.poke("bl_h", 25)  # tenth 25: two seconds open, then the points meet
        g.poke("bl_f", 0)
        g.step(0)
        self.assertEqual(g.mode, DYING)

    def test_falling_through_open_blades_is_a_safe_landing_from_any_height(self) -> None:
        """The hazard is 7 tiles wide, so open there is room to fall between the wedges. If he falls through one the
        landing does not kill, however far he fell (here 152 pixels, where 56 is the limit anywhere else)."""
        g = self.g
        self.arena()
        g.run_until(lambda g: g.mode == PLAY, limit=80)

        def fall(px: int, blade_row: int | None) -> None:
            self.arena()
            self.stand(px, 16)
            g.poke("bl_n", 0 if blade_row is None else 1)
            if blade_row is not None:
                g.poke_bytes(g.labels["bl_c"], [10])
                g.poke_bytes(g.labels["bl_r"], [blade_row])
                g.poke_bytes(g.labels["bl_o"], [0])
            g.poke("bl_h", 0)
            g.poke("bl_f", 0)
            g.poke("bl_s", 0)
            g.poke("state", AIR)
            g.poke("jt", 0xFF)
            g.poke("mode", PLAY)
            g.run_until(lambda g: g.state == GROUND or g.mode == DYING, limit=200, every=1)

        fall(13 * 4, 15)
        self.assertEqual((g.mode, g.state, g.py), (PLAY, GROUND, FLOOR_Y), "through the open middle, 152 pixels")
        fall(15 * 4, 15)
        self.assertEqual((g.mode, g.py), (PLAY, FLOOR_Y), "beside the right wedge")
        fall(13 * 4, None)
        self.assertEqual(g.mode, DYING, "the same fall with no blades kills")
        fall(17 * 4, 15)
        self.assertEqual(g.mode, DYING, "a column the hazard does not cover")
        fall(13 * 4, 1)
        self.assertEqual(g.mode, DYING, "the blades are above where it began")

    def test_chutes_do_not_carry_you_sideways_and_in_the_air_you_pass_through(self) -> None:
        g = self.g
        self.arena()
        for r in (21, 22):
            g.put_tiles(10, r, [T["SLIDE_L"]])  # an up chute: jump over/through it
            g.put_tiles(20, r, [T["SLIDE_R"]])  # a down chute standing on the floor: walk through it
        self.stand(32)
        g.step(RIGHT | FIRE)
        for _ in range(18):
            g.step(RIGHT)
            self.assertNotEqual(g.state, RIDE, "not caught in the air")
        self.assertGreater(g.px, 44)
        g.run_until(lambda g: g.state == GROUND, limit=60, every=1)
        self.stand(60)
        g.run(40, RIGHT)
        self.assertEqual((g.px, g.py), (100, FLOOR_Y), "walked straight through the down chute standing on the floor")
        g.run(30)
        self.assertEqual((g.px, g.py), (100, FLOOR_Y), "nothing carries him")

    def test_the_thread_of_the_chutes_turns_down_and_up_the_stack(self) -> None:
        g = self.g  # on the title screen: the chutes turn in every mode
        helix = {name: ba.helix_rows(TILES, name) for name in ("SLIDE_R", "SLIDE_L")}
        states = {name: [] for name in helix}
        for _ in range(40):
            g.idle()
            charset = g.mem(0x6000, 0x400)
            for name in helix:
                a, b = T[name] * 8, T[name + "_B"] * 8
                states[name].append(list(charset[a : a + 8] + charset[b : b + 8]))
        for name, seen in states.items():
            valid = [[helix[name][(y + ph) % 16] for y in range(16)] for ph in range(16)]
            for st in seen:
                self.assertIn(st, valid, f"{name}: the glyphs always show the thread, scrolled by whole rows")
            changes = [(valid.index(a), valid.index(b)) for a, b in zip(seen, seen[1:]) if a != b]
            self.assertGreaterEqual(len(changes), 15, f"{name} keeps turning")
            for before, after in changes:  # row y shows helix[y + phase]: the phase falls for a thread going down, rises going up
                self.assertEqual((before - after) % 16, 1 if name == "SLIDE_R" else 15, f"{name}: one row {'down' if name == 'SLIDE_R' else 'up'} at a time")


@needs_emulator
class JumpingThroughThings(Arena):
    def test_rising_in_a_jump_ignores_what_is_overhead(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(4, 20, [T["BRICK"]] * 6)  # a ledge just over his head (its top is at y 160)
        self.stand(24)
        g.step(FIRE)
        top = g.py
        for _ in range(60):
            g.step()
            top = min(top, g.py)
        self.assertEqual(FLOOR_Y - top, 34, "no head bump: the full jump")
        self.assertEqual((g.py, g.state), (144, GROUND), "landed on top of the ledge")
        self.stand(24)
        g.put_tiles(4, 19, [T["BRICK"]] * 6)
        g.put_tiles(4, 18, [T["BRICK"]] * 6)  # three thick: the apex is inside it, and he must come out of the bottom
        g.step(FIRE)
        g.run(80)
        self.assertEqual((g.py, g.state), (FLOOR_Y, GROUND), "fell back out of it rather than standing in it")
        self.stand(24)  # inside the slab he can still move sideways (a wall beside him would still stop him)
        g.step(FIRE | RIGHT)
        x0 = g.px
        g.run(14, RIGHT)
        self.assertEqual(g.px, x0 + 9, "not stuck in the block")

    def test_a_jump_crosses_a_ladder_and_a_chute(self) -> None:
        def arc(name):
            self.arena()
            if name:
                for row in (19, 20, 21, 22):
                    self.g.put_tiles(12, row, [T[name]])
            self.stand(40)
            g = self.g
            g.step(FIRE | RIGHT)
            path = [(g.px, g.py, g.state)]
            while g.state == AIR and len(path) < 90:
                g.step(RIGHT | UP)
                path.append((g.px, g.py, g.state))
            return path

        open_path = arc(None)
        for name in ("LADDER", "SLIDE_R", "SLIDE_L"):
            self.assertEqual(arc(name), open_path, name)
        self.arena()
        for row in (21, 22):
            self.g.put_tiles(8, row, [T["LADDER"]])
        self.stand(32, FLOOR_Y - 16)
        g = self.g
        g.poke("state", AIR)
        g.poke("jt", 0xFF)
        g.run_until(lambda g: g.state == GROUND, limit=40, every=1)
        self.assertEqual((g.state, g.py), (GROUND, FLOOR_Y - 16), "a fall, not a jump, still stands on the ladder top")


@needs_emulator
class SlowFall(Arena):
    def test_falling_off_the_bottom_of_the_screen_is_death(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(1, 23, [0] * 38)  # no floor: the abyss
        self.stand(60, 170)
        g.poke("state", AIR)
        g.poke("jt", 0xFF)
        g.run(40)
        self.assertEqual(g.mode, DYING, "below the playfield nothing catches him")
        self.assertGreaterEqual(g.py, 192)

    def test_a_fall_of_7_tiles_is_survived_and_anything_further_kills(self) -> None:
        g = self.g
        self.arena()
        for dist, dies in ((56, False), (57, True)):
            self.stand(60, FLOOR_Y - dist)
            g.poke("state", AIR)
            g.poke("jt", 0xFF)
            g.run(80)
            self.assertEqual((g.deaths, g.mode == DYING), (int(dies), dies), f"a fall of {dist} pixels")


@needs_emulator
class Trampolines(Arena):
    """A trampoline is a platform to walk on. Landing on it from a jump or a fall bounces him up to the next surface
    above him, and the fall cannot kill him. Nothing above him: the bounce rises 26 pixels, shorter than a jump, and he
    keeps bouncing until he lands somewhere else."""

    def build(self, ledge_row: int | None = None, tile: str = "BRICK") -> None:
        self.arena()
        g = self.g
        g.put_tiles(10, 23, [T["TRAMPOLINE_L"], T["TRAMPOLINE"], T["TRAMPOLINE"], T["TRAMPOLINE_R"]])  # (with its end caps)
        if ledge_row is not None:
            g.put_tiles(8, ledge_row, [T[tile]] * 8)

    def jump(self, px: int = 44) -> tuple[int, int]:
        """Jump on the spot, and return the highest point (smallest py) and the frames spent off the ground."""
        g = self.g
        self.stand(px)
        g.step(FIRE)
        top, air = g.py, 1
        for _ in range(150):
            g.step()
            top = min(top, g.py)
            air += g.state == AIR
        return top, air

    def test_a_pad_on_the_third_tile_does_not_hide_the_platform_above(self) -> None:
        """He lands on the brick sitting on the mat. That pad is not the bounce; the platform above is."""
        g = self.g
        self.build(None)
        g.put_tiles(10, 23, [T["TRAMPOLINE_L"], T["TRAMPOLINE"], T["TRAMPOLINE"], T["TRAMPOLINE"], T["TRAMPOLINE"], T["TRAMPOLINE_R"]])
        g.put_tiles(12, 22, [T["BRICK"]])
        g.put_tiles(8, 19, [T["BRICK"]] * 10)
        self.stand(12 * 4, 22 * 8 - 16 - 24)
        g.poke("state", AIR)
        g.poke("jt", 0xFF)
        g.run(160)
        self.assertEqual((g.py, g.state, g.deaths), (19 * 8 - 16, GROUND, 0))

    def test_the_third_tile_still_bounces_when_the_ceiling_stops_short_of_it(self) -> None:
        g = self.g
        self.build(None)
        g.put_tiles(10, 23, [T["TRAMPOLINE_L"], T["TRAMPOLINE"], T["TRAMPOLINE"], T["TRAMPOLINE"], T["TRAMPOLINE"], T["TRAMPOLINE_R"]])
        g.put_tiles(10, 15, [T["BRICK"], T["BRICK"]])  # over the left two tiles only
        self.stand(12 * 4, FLOOR_Y - 20)
        g.poke("state", AIR)
        g.poke("jt", 0xFF)
        g.run_until(lambda g: g.bn > 0, limit=40, every=1)
        self.assertGreater(g.bn, 0, "the third tile bounced")
        for _ in range(140):
            g.step(LEFT if g.px > 11 * 4 else 0)
        self.assertEqual((g.py, g.state, g.deaths), (15 * 8 - 16, GROUND, 0))

    def test_walking_over_it_does_nothing(self) -> None:
        g = self.g
        self.build(18)
        self.stand(30)
        for _ in range(40):
            g.step(RIGHT)
            self.assertEqual((g.py, g.state), (FLOOR_Y, GROUND))
        self.assertGreater(g.px, 66)
        self.assertEqual(g.tile(11, 23), T["TRAMPOLINE"], "nothing was eaten or changed")

    def test_landing_on_it_from_a_jump_bounces_him_up_to_the_platform_above(self) -> None:
        g = self.g
        self.build(18)  # the ledge's top is 5 tiles above the trampoline's
        top, _ = self.jump()
        self.assertEqual(FLOOR_Y - top, 17 + 3 * 11, "rose 50 pixels: 8*5+8, in steps of 3")
        self.assertEqual((g.py, g.state), (18 * 8 - 16, GROUND), "then fell onto the ledge")

    def test_a_one_way_platform_above_is_a_target_too_and_a_far_one_is_reached(self) -> None:
        g = self.g
        self.build(9, "PLATFORM")  # 14 tiles up: the farthest
        self.jump()
        self.assertEqual((g.py, g.state), (9 * 8 - 16, GROUND))

    def test_jumping_away_keeps_the_bounce_height(self) -> None:
        """The ceiling covers only the left of the mat. Steering into the open part does not shorten the bounce."""
        g = self.g
        self.arena()
        g.put_tiles(10, 23, [T["TRAMPOLINE"]] * 11)
        g.put_tiles(10, 16, [T["BRICK"], T["BRICK"]])
        self.stand(13 * 4, FLOOR_Y - 20)
        g.poke("state", AIR)
        g.poke("jt", 0xFF)
        g.run_until(lambda g: g.bn > 0, limit=40, every=1)
        first = g.bn
        self.assertGreater(first, 3, "the ceiling a few tiles over set the bounce")
        g.run_until(lambda g: g.px >= 18 * 4, limit=40, buttons=RIGHT, every=1)
        g.run_until(lambda g: g.bn == 0, limit=80, every=1)
        g.run_until(lambda g: g.bn > 0, limit=120, every=1)
        self.assertEqual((g.bn, g.state, g.deaths), (first, AIR, 0), "empty air to the side does not shorten it")

    def test_jumping_toward_a_higher_platform_does_not_stretch_the_bounce(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(10, 23, [T["TRAMPOLINE"]] * 11)
        g.put_tiles(10, 20, [T["BRICK"]] * 3)
        g.put_tiles(16, 14, [T["BRICK"]] * 4)
        self.stand(11 * 4, FLOOR_Y - 20)
        g.poke("state", AIR)
        g.poke("jt", 0xFF)
        g.run_until(lambda g: g.bn > 0, limit=40, every=1)
        first = g.bn
        self.assertLess(first, 10, "the low ceiling set a short bounce")
        g.run_until(lambda g: g.px >= 17 * 4, limit=50, buttons=RIGHT, every=1)
        g.run_until(lambda g: g.bn == 0, limit=80, every=1)
        g.run_until(lambda g: g.bn > 0, limit=120, every=1)
        self.assertEqual((g.bn, g.state, g.deaths), (first, AIR, 0), "the higher platform does not raise it")

    def test_nothing_above_him_keeps_bouncing_at_jump_height(self) -> None:
        """Walk on, jump, land back: that landing bounces, and so does every landing after it, until he steers off."""
        g = self.g
        self.build(None)
        self.stand(20)  # the brick floor, left of the mat
        for _ in range(28):
            g.step(RIGHT)
            self.assertEqual((g.py, g.state, g.bn, g.tr_t), (FLOOR_Y, GROUND, 0, 0), "walking onto it does not bounce")
        self.assertGreaterEqual(g.px, 40)
        g.step(FIRE)  # on the mat, no direction held: jump straight up and come back down on it
        launches, last, top = 0, 0, g.py
        for _ in range(200):
            g.step()
            top = min(top, g.py)
            if g.bn > last:
                launches += 1
            last = g.bn
            self.assertEqual(g.state, AIR)
        self.assertGreaterEqual(launches, 3, "the landing bounces, and the next ones do too, with no further press")
        self.assertEqual(FLOOR_Y - top, 34, "the jump rises 34, and he keeps bouncing")
        for _ in range(80):
            g.step(RIGHT)  # steer off the mat onto the brick floor
        self.assertEqual(g.state, GROUND)
        self.assertGreaterEqual(g.px, 56)
        for _ in range(30):
            g.step()
            self.assertEqual((g.py, g.state, g.bn), (FLOOR_Y, GROUND, 0), "once he has left it, he stays down")

    def test_a_surface_15_tiles_up_is_out_of_range_so_he_keeps_bouncing_below_it(self) -> None:
        g = self.g
        self.build(8)  # 15 tiles up: too far to be a target
        self.stand(44)
        g.step(FIRE)
        launches, last, top = 0, 0, g.py
        for _ in range(200):
            g.step()
            top = min(top, g.py)
            if g.bn > last:
                launches += 1
            last = g.bn
        self.assertGreaterEqual(launches, 3)
        self.assertEqual(FLOOR_Y - top, 34, "he never reaches the ledge")
        self.assertEqual(g.state, AIR)

    def test_a_long_fall_onto_it_bounces_instead_of_killing(self) -> None:
        g = self.g
        self.build(12)
        self.stand(44, 100)  # 68 pixels above the floor: more than MAX_FALL
        g.poke("state", AIR)
        g.poke("jt", 0xFF)
        g.poke("jumped", 1)  # (the end of a jump that went high)
        g.run(200)
        self.assertEqual((g.py, g.state, g.deaths), (12 * 8 - 16, GROUND, 0))

    def test_the_same_fall_without_a_jump_still_bounces(self) -> None:
        g = self.g
        self.build(12)
        self.stand(44, 100)
        g.poke("state", AIR)
        g.poke("jt", 0xFF)
        g.run(200)
        self.assertEqual((g.py, g.state, g.deaths), (12 * 8 - 16, GROUND, 0), "walked off, not a jump: the trampoline still catches him")

    def test_a_long_fall_onto_it_with_nothing_above_bounces_instead_of_killing(self) -> None:
        g = self.g
        self.build(None)
        self.stand(44, 100)  # 68 pixels: fatal on any other floor
        g.poke("state", AIR)
        g.poke("jt", 0xFF)
        g.run_until(lambda g: g.bn > 0, limit=80, every=1)
        self.assertGreater(g.bn, 0, "the landing bounces")
        self.assertEqual((g.state, g.deaths), (AIR, 0))
        g.run(120)
        self.assertEqual((g.state, g.deaths), (AIR, 0), "and he is still bouncing")

    def walk_off(self, row: int, key: int = RIGHT) -> None:
        """Stand on a ledge (its top row `row`, columns 4-9) and walk off its right end onto the trampoline below. A
        one-way platform hangs above, which is where the bounce lands."""
        g = self.g
        self.build(None)
        g.put_tiles(9, 12, [T["PLATFORM"]] * 8)
        g.put_tiles(4, row, [T["BRICK"]] * 6)
        self.stand(32, row * 8 - 16)
        g.run_until(lambda g: g.state == AIR, limit=40, buttons=key, every=1)
        self.assertEqual((g.jumped, g.jt), (0, 0xFF), "walked off: not a jump")
        g.run(4, key)
        g.run(220)
        self.assertEqual((g.py, g.state, g.deaths), (12 * 8 - 16, GROUND, 0), "bounced up to the platform")
        self.assertEqual(g.tile(11, 23), T["TRAMPOLINE"])

    def test_walking_off_a_ledge_onto_it_bounces_however_far_down(self) -> None:
        for row in (22, 21, 20, 17, 16):  # 1 to 7 tiles lower (the last is 56 pixels)
            with self.subTest(ledge_row=row):
                self.walk_off(row, RIGHT)

    def test_walking_back_and_forth_over_a_row_of_them_does_nothing(self) -> None:
        g = self.g
        self.build(18)
        g.put_tiles(14, 23, [T["TRAMPOLINE"], T["TRAMPOLINE"], T["TRAMPOLINE_R"]])
        for start, key in ((20, RIGHT), (80, LEFT)):
            self.stand(start)
            for _ in range(60):
                g.step(key)
                self.assertEqual((g.py, g.state, g.tr_t, g.jumped), (FLOOR_Y, GROUND, 0, 0))
        self.assertLess(g.px, 30)
        self.assertEqual(g.tile(11, 23), T["TRAMPOLINE"])

    def test_a_jump_sets_the_flag_and_any_landing_clears_it(self) -> None:
        g = self.g
        self.arena()  # brick floor: a landing that is not a trampoline
        self.stand(44)
        g.step(FIRE)
        self.assertEqual((g.state, g.jumped), (AIR, 1))
        g.run_until(lambda g: g.state == GROUND, limit=100, every=1)
        self.assertEqual(g.jumped, 0)

    def test_the_whole_run_sags_like_a_rubber_band_and_ends_restored(self) -> None:
        g = self.g
        self.arena()
        L, M, R = T["TRAMPOLINE_L"], T["TRAMPOLINE"], T["TRAMPOLINE_R"]
        sags = [M, T["TRAMPOLINE_S1"], T["TRAMPOLINE_S2"], T["TRAMPOLINE_S3"]]
        g.put_tiles(5, 23, [L] + [M] * 6 + [R])  # the run he bounces on: columns 5-12 (the posts at both ends)
        g.put_tiles(20, 23, [L, M, M, R])  # a second one, which must not move
        g.put_tiles(6, 18, [T["BRICK"]] * 8)  # the ledge he is thrown up to
        self.stand(32)  # column 8
        g.step(FIRE)
        frames = []
        for _ in range(110):
            g.step()
            row = list(g.mem(g.screen_addr + 23 * 40, 256))
            frames.append((row[5:13], row[20:24], g.tr_t))
        self.assertEqual((g.py, g.state), (18 * 8 - 16, GROUND), "he still bounced up onto the ledge")
        self.assertTrue(all(run[0] == L and run[-1] == R for run, _, _ in frames), "the end caps are the posts: never redrawn")
        self.assertTrue(all(other == [L, M, M, R] for _, other, _ in frames), "another trampoline on the screen does not move")
        moving = [i for i, (run, _, _) in enumerate(frames) if run != [L] + [M] * 6 + [R]]
        self.assertTrue(20 <= len(moving) <= 30, f"the wobble lasts {len(moving)} frames")
        self.assertEqual(moving, list(range(moving[0], moving[-1] + 1)), "in one go")
        seen = {t for run, _, _ in frames for t in run[1:-1]}
        self.assertEqual(seen, {*sags, T["TRAMPOLINE_TAUT"]}, "sags 1, 2, 3 and back up taut")
        for col in range(1, 7):
            self.assertTrue(any(run[col] != M for run, _, _ in frames), f"tile {col} of the run moves too")
        deepest = next(run for run, _, _ in frames if run[3] == sags[3])  # (the middle of his feet: column 8)
        self.assertTrue(sags.index(deepest[3]) > sags.index(deepest[1]) and sags.index(deepest[3]) > sags.index(deepest[6]),
                        "deepest where he landed, tapering towards the ends")
        self.assertEqual(frames[-1][0], [L] + [M] * 6 + [R], "plain again")
        self.assertEqual((frames[-1][2], g.tr_t), (0, 0))

    def test_a_restart_in_the_middle_of_the_wobble_puts_the_plain_tiles_back(self) -> None:
        g = self.g
        self.build(18)
        self.stand(44)
        g.step(FIRE)
        g.run_until(lambda g: g.tr_t > 6, limit=60, every=1)
        self.assertGreater(g.tr_t, 6)
        g.poke("px", 100)  # (the brick floor) and a fall that kills
        g.poke("py", 60)
        g.poke("state", AIR)
        g.poke("jt", 0xFF)
        g.poke("bn", 0)
        g.poke("jumped", 0)  # not a jump: `fall` is the whole drop, and 100 pixels of it kills
        g.poke("fall", 100)
        g.run_until(lambda g: g.mode == DYING, limit=100, every=1)
        g.run_until(lambda g: g.mode == SPAWN, limit=DIE_FRAMES + 20, every=1)
        self.assertEqual(g.tr_t, 0)
        screen = g.mem(g.screen_addr, 1024)
        self.assertFalse({T["TRAMPOLINE_S1"], T["TRAMPOLINE_S2"], T["TRAMPOLINE_S3"], T["TRAMPOLINE_TAUT"]} & set(screen))

    def test_he_bounces_again_off_a_trampoline_on_the_upper_level(self) -> None:
        g = self.g
        self.build(12)
        g.put_tiles(8, 18, [T["TRAMPOLINE"]] * 8)
        self.stand(44)
        g.step(FIRE)
        bounces, last = 0, 0
        for _ in range(250):
            g.step()
            if g.state == AIR:
                self.assertEqual(g.jumped, 1, "a bounce is still a jump")
            bounces += g.bn > last  # (a bounce loads the extra full-speed frames)
            last = g.bn
        self.assertEqual((g.py, g.state, g.jumped), (12 * 8 - 16, GROUND, 0), "first to the upper trampoline, then on to the ledge above it")
        self.assertEqual(bounces, 2, "two bounces, one off each trampoline")


@needs_emulator
class VanishingBlocks(Arena):
    def build(self) -> None:
        self.arena()
        self.g.put_tiles(10, 20, [T["VANISH"]] * 3)
        self.stand(40, 144)

    def test_a_vanishing_block_goes_after_a_while_and_only_the_one_you_stood_on(self) -> None:
        g = self.g
        self.build()
        g.run(10)
        self.assertIn(g.tile(10, 20), (T["VANISH"], T["VANISH_B"]))
        g.run(10)
        self.assertEqual(g.py, 144, "still standing on it")
        g.run(25)
        self.assertEqual(g.tile(10, 20), 0)
        self.assertEqual((g.tile(11, 20), g.tile(12, 20)), (T["VANISH"], T["VANISH"]))
        g.run(15)
        self.assertEqual((g.py, g.state), (FLOOR_Y, GROUND), "fell to the floor")

    def test_it_flickers_while_the_fuse_burns(self) -> None:
        g = self.g
        self.build()
        seen = set()
        for _ in range(28):
            g.step()
            seen.add(g.tile(10, 20))
        self.assertEqual(seen, {T["VANISH"], T["VANISH_B"]})

    def test_it_comes_back(self) -> None:
        g = self.g
        self.build()
        g.run(40)
        self.assertEqual(g.tile(10, 20), 0)
        g.run(150)
        self.assertEqual(g.tile(10, 20), 0, "back only after about three seconds")
        g.run(60)
        self.assertEqual(g.tile(10, 20), T["VANISH"])

    def test_you_can_run_across_a_row_of_them(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(10, 20, [T["VANISH"]] * 6)
        g.put_tiles(4, 20, [T["BRICK"]] * 6)
        g.put_tiles(16, 20, [T["BRICK"]] * 6)
        self.stand(30, 144)
        g.run(50, RIGHT)
        self.assertEqual((g.py, g.state), (144, GROUND))
        self.assertGreater(g.px, 16 * 4)


@needs_emulator
class Teleports(Arena):
    """Stand on a teleporter for a second: he dissolves and is rebuilt on the next one (reading order of each one's first tile)."""

    A = (5, 20)  # first tiles; each teleporter is three tiles wide
    B = (25, 15)
    C = (15, 10)

    def build(self, a: str = "TELEPORT", b: str | None = "TELEPORT", c: str | None = None, on: str = "A") -> None:
        self.arena()
        g = self.g
        for name, spec in (("A", a), ("B", b), ("C", c)):
            if spec:
                col, row = getattr(self, name)
                g.put_tiles(col, row, [T[spec]] * 3)
        col, row = getattr(self, on)
        self.stand(col * 4 + 4, row * 8 - 16)
        self.second = self.g.fps

    def arrival(self, name: str) -> tuple[int, int]:
        col, row = getattr(self, name)
        return col * 4, row * 8 - 16

    def wait_for_teleport(self, limit: int = 80) -> int:
        return self.g.run_until(lambda g: g.mode == TELE, limit=limit, every=1)

    def hop(self) -> None:
        """Leave the ground and land on the same teleporter again (arriving locks it until he does)."""
        g = self.g
        g.step(FIRE)
        g.run_until(lambda g: g.state == GROUND, limit=100, every=1)

    def land_after_teleport(self) -> tuple[int, int]:
        g = self.g
        g.run(TELE_FRAMES)
        self.assertEqual(g.mode, PLAY)
        return g.px, g.py

    def test_standing_on_one_for_a_second_moves_him_to_the_other(self) -> None:
        g = self.g
        self.build()
        self.assertIn(g.fps, (50, 60))
        ran = self.wait_for_teleport()
        self.assertIn(ran, range(g.fps - 2, g.fps + 2), "a second")
        self.assertEqual(g.mode, TELE)
        self.assertEqual(self.land_after_teleport(), self.arrival("B"))
        self.assertEqual((g.state, g.mode), (GROUND, PLAY))

    def test_he_is_rebuilt_at_the_first_tile_even_when_he_stood_at_the_far_end(self) -> None:
        self.build()
        self.stand(self.A[0] * 4 + 8, self.A[1] * 8 - 16)
        self.wait_for_teleport()
        self.assertEqual(self.land_after_teleport(), self.arrival("B"))

    def test_the_dissolve_takes_the_picture_out_and_puts_it_back(self) -> None:
        g = self.g
        self.build()
        self.wait_for_teleport()
        masks = []
        for _ in range(TELE_FRAMES - 1):
            g.step()
            masks.append(g.tp_s4)
        self.assertEqual(masks[:16], [4 * i for i in range(1, 17)])
        self.assertEqual(masks[16:], [4 * i for i in range(16, 1, -1)])
        g.step()
        self.assertEqual((g.mode, g.tp_s4), (PLAY, 0))

    def test_he_cannot_be_steered_while_he_is_gone(self) -> None:
        g = self.g
        self.build()
        self.wait_for_teleport()
        g.run(TELE_FRAMES, RIGHT | FIRE)
        self.assertEqual(g.mode, PLAY)
        self.assertEqual((g.px, g.py), self.arrival("B"))

    def test_walking_along_it_counts(self) -> None:
        g = self.g
        self.build()
        self.stand(self.A[0] * 4 - 2, self.A[1] * 8 - 16)  # hanging over its left end
        g.run(self.second // 2)
        g.run(6, RIGHT)
        self.assertEqual(g.py, self.A[1] * 8 - 16, "still on it")
        g.run(self.second // 2 - 4)
        self.assertEqual(g.mode, TELE, "the whole time counted: walking along a teleporter is staying on it")

    def test_leaving_it_starts_the_count_over(self) -> None:
        g = self.g
        self.build()
        g.run(self.second - 10)
        g.run(30, RIGHT)  # off the end and down to the floor
        self.assertEqual(g.py, FLOOR_Y)
        g.run(self.second + TELE_FRAMES)
        self.assertEqual((g.mode, g.py), (PLAY, FLOOR_Y), "leaving started the count over, and he is not on one now")

    def test_jumping_off_starts_over(self) -> None:
        g = self.g
        self.build()
        g.run(self.second - 10)
        self.hop()
        self.assertLess(g.tp_t, 20)
        self.assertEqual(g.mode, PLAY)
        g.run(10)
        self.assertEqual(g.mode, PLAY, "the second does not carry over a jump")

    def test_walking_over_one_does_nothing(self) -> None:
        g = self.g
        self.build()
        self.stand(self.A[0] * 4 - 2, self.A[1] * 8 - 16)
        g.run(100, RIGHT)  # across the pad in a dozen frames and off the end
        self.assertEqual((g.mode, g.py), (PLAY, FLOOR_Y))
        self.assertGreater(g.px, self.A[0] * 4 + 12)

    def test_a_level_with_one_teleporter_does_nothing(self) -> None:
        g = self.g
        self.build(b=None)
        g.run(self.second * 2 + TELE_FRAMES)
        self.assertEqual(g.mode, PLAY)
        self.assertEqual((g.px, g.py), (self.A[0] * 4 + 4, self.A[1] * 8 - 16))

    def test_after_arriving_it_waits_until_he_has_left_the_ground(self) -> None:
        g = self.g
        self.build()
        self.wait_for_teleport()
        self.land_after_teleport()
        self.assertEqual(g.tp_lock, 1)
        g.run(self.second * 2)
        self.assertEqual((g.mode, g.px, g.py), (PLAY, *self.arrival("B")), "not back again by itself")
        self.hop()
        self.assertGreater(g.tp_t, 0, "the landing starts the count")
        self.wait_for_teleport()
        self.assertEqual(self.land_after_teleport(), self.arrival("A"))

    def test_it_flickers_while_he_charges_and_is_plain_again_afterwards(self) -> None:
        g = self.g
        self.build()
        seen = set()
        for _ in range(self.second - 4):
            g.step()
            seen.add(g.tile(self.A[0], self.A[1]))
        self.assertEqual(seen, {T["TELEPORT"], T["TELEPORT"] | 0x80})
        self.wait_for_teleport()
        g.run(TELE_FRAMES)
        for name in "AB":
            col, row = getattr(self, name)
            self.assertEqual([g.tile(col + i, row) for i in range(3)], [T["TELEPORT"]] * 3, name)

    def test_the_pad_he_has_left_early_is_not_left_glowing(self) -> None:
        g = self.g
        self.build()
        g.run(7)
        g.run(30, RIGHT)
        g.run(2)
        self.assertEqual([g.tile(self.A[0] + i, self.A[1]) for i in range(3)], [T["TELEPORT"]] * 3)

    def test_the_teleporters_go_round_in_reading_order(self) -> None:
        self.build(c="TELEPORT")
        order = []
        for _ in range(4):
            self.wait_for_teleport(limit=120)
            order.append(self.land_after_teleport())
            self.hop()
        # from A (the last in reading order) to C (first), then B, then A, then C again
        self.assertEqual(order, [self.arrival("C"), self.arrival("B"), self.arrival("A"), self.arrival("C")])

    def test_a_one_use_teleporter_becomes_a_plain_platform_once_he_has_gone(self) -> None:
        g = self.g
        self.build(a="TELEPORT_ONCE")
        self.wait_for_teleport()
        g.run(TELE_FRAMES)
        col, row = self.A
        self.assertEqual([g.tile(col + i, row) for i in range(3)], [T["BRICK"]] * 3)
        self.assertEqual(self.arrival("B"), (g.px, g.py))
        # from the other one nothing happens now, it is the only teleporter left
        self.hop()
        g.run(self.second * 2 + TELE_FRAMES)
        self.assertEqual((g.mode, g.px, g.py), (PLAY, *self.arrival("B")))

    def test_the_brick_it_became_is_solid_and_has_no_dots(self) -> None:
        g = self.g
        self.build(a="TELEPORT_ONCE")
        self.wait_for_teleport()
        g.run(TELE_FRAMES)
        col, row = self.A
        self.stand(col * 4 + 4, row * 8 - 16)
        g.run(self.second * 2)
        self.assertEqual((g.mode, g.py), (PLAY, row * 8 - 16), "stands on it like on any platform")
        self.assertEqual(g.tp_t, 0)

    def test_a_one_use_teleporter_is_a_destination_until_it_is_used(self) -> None:
        g = self.g
        self.build(a="TELEPORT_ONCE", on="B")
        self.wait_for_teleport()
        self.assertEqual(self.land_after_teleport(), self.arrival("A"))
        col, row = self.A
        self.assertEqual([g.tile(col + i, row) for i in range(3)], [T["TELEPORT_ONCE"]] * 3, "arriving does not use it up")
        self.hop()
        self.wait_for_teleport()
        self.assertEqual(self.land_after_teleport(), self.arrival("B"))
        self.assertEqual([g.tile(col + i, row) for i in range(3)], [T["BRICK"]] * 3, "leaving does")

    def test_the_one_use_teleporters_in_a_ring_are_skipped_once_used(self) -> None:
        g = self.g
        self.build(a="TELEPORT_ONCE", b="TELEPORT", c="TELEPORT_ONCE", on="A")
        # A -> C (first in reading order, a one-use one: used up behind him at A) ...
        self.wait_for_teleport()
        self.assertEqual(self.land_after_teleport(), self.arrival("C"))
        self.hop()
        self.wait_for_teleport()  # ... C -> B (A is brick now), C turns into brick
        self.assertEqual(self.land_after_teleport(), self.arrival("B"))
        self.hop()
        g.run(self.second * 2 + TELE_FRAMES)
        self.assertEqual((g.mode, g.px, g.py), (PLAY, *self.arrival("B")), "B is the only teleporter left")
        self.assertEqual(g.tile(*self.A), T["BRICK"])
        self.assertEqual(g.tile(*self.C), T["BRICK"])

    def test_nothing_else_is_disturbed_by_the_scan(self) -> None:
        g = self.g
        self.build(c="TELEPORT")
        before = [g.screen()[r] for r in range(24)]
        self.wait_for_teleport()
        g.run(TELE_FRAMES)
        self.assertEqual([g.screen()[r] for r in range(24)], before, "no marks left behind in the map")


@needs_emulator
class BombBlocks(Arena):
    def build(self, px: int) -> None:
        self.arena()
        self.g.put_tiles(10, 20, [T["EXPLOSIVE"]] * 3)
        self.stand(px, 144)

    def test_stay_on_a_bomb_block_and_it_kills_you(self) -> None:
        g = self.g
        self.build(40)
        frames = g.run_until(lambda g: g.mode == DYING, limit=80, every=1)
        self.assertTrue(40 <= frames <= 50, frames)
        self.assertEqual(g.tile(10, 20), T["BOOM"])

    def test_the_fuse_is_visible(self) -> None:
        g = self.g
        self.build(40)
        seen = set()
        for _ in range(30):
            g.step()
            seen.add(g.tile(10, 20))
        self.assertEqual(seen, {T["EXPLOSIVE"], T["EXPLOSIVE_B"]})

    def test_run_away_and_the_whole_row_goes_off_in_a_chain(self) -> None:
        g = self.g
        self.build(48)  # on the right-hand block
        lives = g.lives
        g.run_until(lambda g: g.tile(12, 20) == T["BOOM"], limit=80, buttons=RIGHT, every=1)
        self.assertIn(g.tile(11, 20), (T["EXPLOSIVE"], T["EXPLOSIVE_B"]), "the next one is lit but has not gone yet")
        g.run(90, RIGHT)
        self.assertEqual([g.tile(c, 20) for c in (10, 11, 12)], [0, 0, 0])
        self.assertEqual((g.mode, g.lives), (PLAY, lives), "you got clear")

    def test_a_blast_takes_out_bomb_blocks_above_and_below_it_too(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(10, 20, [T["EXPLOSIVE"]])
        g.put_tiles(10, 19, [T["EXPLOSIVE"]])
        g.put_tiles(14, 20, [T["EXPLOSIVE"]])  # not adjacent: unaffected
        self.stand(40, 144)
        g.run(80, LEFT)  # step off and run
        self.assertEqual((g.tile(10, 20), g.tile(10, 19)), (0, 0))
        self.assertEqual(g.tile(14, 20), T["EXPLOSIVE"])

    def arm(self, col: int, row: int, fuse: int = 2) -> None:
        """A bomb block at (col, row) with its fuse already burning."""
        g = self.g
        g.put_tiles(col, row, [T["EXPLOSIVE"]])
        for name, value in (("tt_col", col), ("tt_row", row), ("tt_t", fuse), ("tt_ph", 0), ("tt_kind", 0), ("tt_orig", T["EXPLOSIVE"])):
            g.poke_bytes(g.labels[name], [value])

    def test_a_bomb_going_off_just_over_your_head_does_not_hurt(self) -> None:
        g = self.g
        self.arena()
        self.stand(40)  # head at y 168; the block's bottom is at 167
        self.arm(10, 20)
        g.run(8)
        self.assertEqual(g.tile(10, 20), T["BOOM"])
        self.assertEqual(g.mode, PLAY)

    def test_a_bomb_going_off_beside_your_knees_does_not_hurt_but_beside_your_feet_does(self) -> None:
        g = self.g
        self.arena()
        self.stand(36)
        self.arm(10, 21)  # a tile above his feet
        g.run(8)
        self.assertEqual(g.mode, PLAY)
        self.arena()
        self.stand(36)
        self.arm(10, 22)  # level with his feet
        g.run(8)
        self.assertEqual(g.mode, DYING)

    def test_the_blast_does_not_reach_far(self) -> None:
        g = self.g
        self.build(48)
        g.run_until(lambda g: g.tile(12, 20) == T["BOOM"], limit=80, buttons=RIGHT, every=1)
        self.assertEqual(g.mode, PLAY)
        self.assertGreater(g.px, 60)

    def test_only_standing_on_a_block_lights_it(self) -> None:
        g = self.g
        self.build(100)  # elsewhere on the floor
        g.run(100)
        self.assertEqual([g.tile(c, 20) for c in (10, 11, 12)], [T["EXPLOSIVE"]] * 3)
        self.assertEqual(g.mode, PLAY)

    def test_jumping_over_a_bomb_block_does_not_light_it(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(10, 22, [T["EXPLOSIVE"]])
        self.stand(28)
        g.step(FIRE | RIGHT)
        g.run(30, RIGHT)
        g.run(80)
        self.assertEqual(g.mode, PLAY)


@needs_emulator
class EndCaps(Arena):
    """Platform end caps look different but behave exactly like the plain tile."""

    def test_caps_are_solid_and_stand_for_their_tile(self) -> None:
        self.arena()
        self.g.put_tiles(10, 20, [T["BRICK_L"], T["BRICK"], T["BRICK_R"]])
        self.stand(40, 144)
        self.g.run(10)
        self.assertEqual((self.g.py, self.g.state), (144, GROUND), "stands on a cap")
        self.g.run(30, RIGHT)  # walks off the right end onto the floor
        self.assertEqual(self.g.py, FLOOR_Y)

    def test_you_cannot_walk_through_a_cap(self) -> None:
        self.arena()
        self.g.put_tiles(20, 21, [T["BRICK_L"]] * 1)
        self.g.put_tiles(20, 22, [T["BRICK_L"]] * 1)
        self.stand(60)
        self.g.run(40, RIGHT)
        self.assertEqual(self.g.px, 20 * 4 - 4)

    def test_a_belt_end_cap_drifts_you_like_the_belt(self) -> None:
        self.arena()
        self.g.put_tiles(8, 23, [T["CONV_R_FAST_L"]] + [T["CONV_R_FAST"]] * 29 + [T["CONV_R_FAST_R"]])
        self.stand(60)
        self.assertEqual(self.moved(20), 40)
        self.stand(32)  # on the left cap itself (column 8)
        self.assertEqual(self.moved(5), 10)

    def test_an_ice_cap_is_slippery_too(self) -> None:
        self.arena()
        self.g.put_tiles(1, 23, [T["ICE_L"]] + [T["ICE"]] * 36 + [T["ICE_R"]])
        self.stand(8)  # on the left cap
        self.g.run(12, RIGHT)
        at = self.g.px
        self.g.run(40)
        self.assertGreater(self.g.px - at, 8)

    def test_a_one_way_cap_is_still_one_way(self) -> None:
        self.arena()
        self.g.put_tiles(10, 21, [T["PLATFORM_L"]] + [T["PLATFORM"]] * 3 + [T["PLATFORM_R"]])
        self.stand(44)
        self.g.step(FIRE)
        self.g.run(40)
        self.assertEqual((self.g.py, self.g.state), (FLOOR_Y - 16, GROUND))

    def test_a_bomb_block_end_goes_off_and_sets_off_its_neighbours(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(10, 20, [T["EXPLOSIVE_L"], T["EXPLOSIVE"], T["EXPLOSIVE_R"]])
        self.stand(48, 144)  # on the right end
        g.run_until(lambda g: g.tile(12, 20) == T["BOOM"], limit=80, buttons=RIGHT, every=1)
        g.run(90, RIGHT)
        self.assertEqual([g.tile(c, 20) for c in (10, 11, 12)], [0, 0, 0])
        self.assertEqual(g.mode, PLAY)

    def test_the_end_caps_of_a_belt_animate_with_the_belt(self) -> None:
        g = self.g  # the title screen: belts animate in every mode
        seen = []
        for _ in range(20):
            g.idle()
            page = g.mem(0x6200, 256)  # glyph ids 64-95 live in $6200-$62FF
            row = lambda name: page[T[name] * 8 - 0x200]
            seen.append((row("CONV_R"), row("CONV_R_L"), row("CONV_R_R"), row("CONV_R_LR")))
        for sample in seen:
            self.assertEqual(len(set(sample)), 1, f"the caps show the same moving surface as the belt: {sample}")
        self.assertGreater(len({s[0] for s in seen}), 1)

    def test_the_caps_art_is_drawn_below_the_moving_surface(self) -> None:
        g = self.g
        page = g.mem(0x6200, 256)
        plain = page[T["CONV_R"] * 8 - 0x200 + 2 : T["CONV_R"] * 8 - 0x200 + 8]
        cap = page[T["CONV_R_L"] * 8 - 0x200 + 2 : T["CONV_R_L"] * 8 - 0x200 + 8]
        self.assertNotEqual(plain, cap)


@needs_emulator
class Pegs(Arena):
    """Map 5 (index 4) has one peg on a floating block in tile columns 24-31, row 11."""

    def test_the_peg_starts_at_the_end_of_its_block_nearest_where_it_was_placed(self) -> None:
        self.goto(4)
        self.assertEqual(self.g.pg_n, 1)
        x, d, _ = self.peg()
        self.assertEqual((x, d), (32 * 4, 255), "starts at the right end (the chute head after the bricks), heading left")
        self.assertEqual(bytes(self.g.bss("pg_y", 1)), bytes([80]))
        page = self.g.mem(self.g.pm0 + 0x100, 256)  # Player 1
        self.assertEqual(page[32 + 80 : 32 + 88], bytes([0x70, 0x70, 0x30, 0x70, 0x50, 0x70, 0x70, 0x50]), "heading left: the towel as drawn, its face on the left")

    def test_a_peg_faces_the_way_it_travels_and_turns_over_when_it_turns(self) -> None:
        """Left is the picture as drawn: its face (the outer column with one blank pixel) on the left. Heading right the
        three columns turn over in place. The picture changes when the rest at the end is over, before the next step."""
        self.goto(4)
        g = self.g
        left = bytes([0x70, 0x70, 0x30, 0x70, 0x50, 0x70, 0x70, 0x50])
        right = bytes([0x70, 0x70, 0x60, 0x70, 0x50, 0x70, 0x70, 0x50])
        self.assertNotEqual(left, right)
        y = g.bss("pg_y", 1)[0]

        def shape() -> bytes:
            return bytes(g.mem(g.pm0 + 0x100, 256)[32 + y : 32 + y + 8])

        self.assertEqual(self.peg()[1], 255)
        self.assertEqual(shape(), left)
        g.run_until(lambda g: self.peg()[2] & 0x80, limit=400, every=1)  # resting at the left end, still facing left
        self.assertEqual((self.peg()[1], shape()), (255, left))
        g.run_until(lambda g: self.peg()[1] == 1, limit=400, every=1)  # the rest is over: it turns
        self.assertEqual(shape(), right, "now heading right, and the picture has turned over")
        g.run_until(lambda g: self.peg()[2] & 0x80, limit=800, every=1)  # at the right end
        self.assertEqual(shape(), right)
        g.run_until(lambda g: self.peg()[1] == 255, limit=400, every=1)
        self.assertEqual(shape(), left, "and back to the original when it points left again")

    def test_the_peg_sweeps_its_block_end_to_end_and_rests_at_each_end(self) -> None:
        self.goto(4)
        g = self.g
        xs = []
        for _ in range(60):
            g.run(10)
            xs.append(self.peg())
        # the whole platform of row 11, whatever it is made of: the step at column 23 before the bricks (24-31) and the
        # head of the down chute at column 32 after them are part of it
        lo, hi = 23 * 4, 32 * 4
        self.assertTrue(all(lo <= x <= hi for x, _, _ in xs), [x for x, _, _ in xs])
        self.assertEqual((min(x for x, _, _ in xs), max(x for x, _, _ in xs)), (lo, hi))
        self.assertEqual({d for _, d, _ in xs}, {1, 255})
        self.assertTrue(any(w > 0 for _, _, w in xs), "it rests at the ends")

    def test_the_peg_walks_the_platform_as_it_is_now(self) -> None:
        """A gap that opens in its platform (a bomb block, a sliding platform leaving) shortens the patrol; closing it
        again, or a platform arriving, lengthens it. The run is read from the screen at each tile boundary."""
        self.goto(4)
        g = self.g
        self.assertEqual(self.peg()[:2], (32 * 4, 255))
        g.put_tiles(27, 11, [T["EMPTY"]] * 2)  # columns 27 and 28 gone from under the peg's path
        g.run_until(lambda g: self.peg()[2] & 0x80, limit=400, every=1)
        self.assertEqual(self.peg()[:2], (29 * 4, 255), "it rests at the last column before the gap, pointing at it")
        g.run_until(lambda g: self.peg()[2] == 0, limit=100, every=1)
        self.assertEqual(self.peg()[:2], (29 * 4, 1), "and then turns back")
        g.run_until(lambda g: self.peg()[2] & 0x80, limit=400, every=1)
        self.assertEqual(self.peg()[0], 32 * 4, "the far end is unchanged")
        g.run_until(lambda g: self.peg()[2] == 0, limit=100, every=1)
        g.run_until(lambda g: self.peg()[2] & 0x80, limit=400, every=1)
        self.assertEqual(self.peg()[:2], (29 * 4, 255), "left again, to the gap")
        g.put_tiles(27, 11, [T["BRICK"]] * 2)  # the gap closes during the rest
        g.run_until(lambda g: self.peg()[2] == 0, limit=100, every=1)
        self.assertEqual(self.peg()[1], 255, "no turn: the platform goes on")
        g.run_until(lambda g: self.peg()[2] & 0x80, limit=800, every=1)
        self.assertEqual(self.peg()[0], 23 * 4, "all the way to the old end")

    def test_a_peg_whose_platform_is_gone_beside_it_stays_on_its_tile(self) -> None:
        self.goto(4)
        g = self.g
        g.put_tiles(23, 11, [T["EMPTY"]] * 9)  # everything but the chute head at column 32 under it
        for _ in range(60):
            g.run(10)
            self.assertEqual(self.peg()[0], 32 * 4)

    def test_the_peg_moves_half_a_pixel_a_frame_after_its_rest(self) -> None:
        self.goto(4)
        g = self.g
        g.run(PEG_WAIT + 1)
        x0 = self.peg()[0]
        g.run(40)
        self.assertEqual(x0 - self.peg()[0], 20)

    def test_the_peg_pushes_you_along_ahead_of_it(self) -> None:
        self.goto(4)
        g = self.g
        self.stand(100, 72)  # on the block
        g.run(150)
        self.assertEqual(g.mode, PLAY)
        self.assertLess(g.px, 23 * 4, "pushed back to the end of the platform, past the step at its end, and off")

    def test_the_peg_runs_the_whole_platform_and_carries_you_to_its_end_whatever_is_in_it(self) -> None:
        self.goto(4)
        g = self.g
        self.assertEqual(g.bss("pg_min", 1)[0], 23 * 4)
        self.assertEqual(g.bss("pg_max", 1)[0], 32 * 4)
        # fast belts running against the push, a ladder and a step standing on the platform
        g.put_tiles(25, 11, [T["CONV_L_FAST"]] * 3)
        g.put_tiles(27, 10, [T["LADDER"]])
        g.put_tiles(29, 10, [T["STAIR"]])
        g.poke_bytes(g.labels["pg_x"], [96])
        g.poke_bytes(g.labels["pg_dir"], [1])
        g.poke_bytes(g.labels["pg_wait"], [0])
        self.stand(104, 72)
        far, states = 0, set()
        for _ in range(400):
            g.step()
            far = max(far, g.px)
            states.add(g.state)
            if g.state == RIDE:
                break
        self.assertEqual(g.mode, PLAY)
        self.assertGreaterEqual(far, 31 * 4, f"carried to the far end of the platform (got to {far})")
        self.assertIn(RIDE, states, "and off it: onto the down chute that starts at its end")

    def test_pushed_over_a_spike_he_still_dies_of_it(self) -> None:
        self.goto(4)
        g = self.g
        g.put_tiles(28, 10, [T["SPIKE"]])
        g.poke_bytes(g.labels["pg_x"], [96])
        g.poke_bytes(g.labels["pg_dir"], [1])
        g.poke_bytes(g.labels["pg_wait"], [0])
        self.stand(104, 72)
        g.run_until(lambda g: g.mode != PLAY, limit=300, every=1)
        self.assertEqual(g.mode, DYING)

    def test_a_peg_only_pushes_a_player_whose_feet_are_beside_it(self) -> None:
        g = self.g
        self.goto(4)
        # the peg is 8 lines tall at y 80: his feet (py + 15) must be on one of those lines
        for py, pushed in ((72, True), (64, False), (80, False)):
            g.poke_bytes(g.labels["pg_x"], [100])
            g.poke_bytes(g.labels["pg_wait"], [0])
            g.poke_bytes(g.labels["pg_dir"], [255])
            g.poke("px", 100)
            g.poke("py", py)
            g.poke("state", AIR)
            g.poke("jt", 0xFF)
            g.poke("fall", 0)
            g.step()
            self.assertEqual(g.px < 100, pushed, f"py {py}: px is {g.px}")

    def test_the_peg_leaves_you_alone_when_you_are_behind_it(self) -> None:
        self.goto(4)
        g = self.g
        g.poke_bytes(g.labels["pg_x"], [100])  # the peg is to his left, heading left: he is behind it (not at column 31-32: the chute there would catch him)
        self.stand(110, 72)
        g.run(PEG_WAIT - 5)
        self.assertEqual((g.px, g.py), (110, 72))

    def test_you_can_jump_over_a_peg(self) -> None:
        self.goto(4)
        g = self.g
        self.stand(100, 72)
        g.run_until(lambda g: self.peg()[0] <= g.px + 14, limit=200, every=1)
        g.step(FIRE | RIGHT)
        g.run(21, RIGHT)
        g.run(8)
        peg_x = self.peg()[0]
        self.assertEqual((g.mode, g.state), (PLAY, GROUND))
        self.assertGreater(g.px, peg_x + 3, "got to the other side")
        self.assertEqual(g.py, 72, "still on the block")

    def test_pegs_do_not_exist_in_levels_without_them(self) -> None:
        self.goto(1)
        self.assertEqual(self.g.pg_n, 0)
        self.assertEqual(self.g.mem(self.g.pm0 + 0x100, 256), bytes(256))


@needs_emulator
class FactoryLevels(Arena):
    def count_items(self, n: int) -> int:
        """Everything to collect in map n: its dots and its items, as the asset tool counted them."""
        text = (ROOT / "src" / "gen" / "levels.inc").read_text()
        return int(re.search(rf"LEVEL{n}_ITEMS = (\d+)", text).group(1))

    def test_map_4_loads(self) -> None:
        self.goto(3)
        g = self.g
        self.assertEqual((g.level, g.lvlidx, g.left), (4, 3, self.count_items(4)))
        self.assertEqual(g.pg_n, 0)
        self.assertEqual((g.px, g.py, g.state), (8, 168, GROUND))
        self.assertIn("LEVEL 04", self.hud_text())

    def test_map_5_loads(self) -> None:
        self.goto(4)
        g = self.g
        self.assertEqual((g.level, g.lvlidx, g.left), (5, 4, self.count_items(5)))
        self.assertEqual((g.px, g.py, g.state), (8, 168, GROUND))

    def hud_text(self) -> str:
        return decode(self.g.mem(self.g.screen_addr, 256)[:40])

    def test_map_4_has_belts_that_animate_and_ice(self) -> None:
        self.goto(3)
        row = self.g.mem(self.g.screen_addr + 23 * 40, 256)[:40]
        self.assertIn(T["CONV_R_FAST"], row)
        self.assertIn(T["ICE"], row)

    def test_after_the_last_map_a_game_goes_back_to_map_1(self) -> None:
        g = self.start()
        g.poke("lvlidx", 4)
        g.poke("mode", CLEAR)
        g.poke("mtimer", CLEAR_FRAMES - 1)
        g.step()
        self.assertEqual(g.lvlidx, 0)

    def test_the_attract_mode_stays_on_the_maps_the_ai_can_play(self) -> None:
        g = self.start()
        g.poke("demo", 1)
        g.poke("lvlidx", 2)
        g.poke("mode", CLEAR)
        g.poke("mtimer", CLEAR_FRAMES - 1)
        g.step()
        self.assertEqual(g.lvlidx, 0)
        g.poke("demo", 0)


@needs_emulator
class SlidingPlatforms(Arena):
    def arm(self, col: int, row: int, length: int, direction: int, horizontal: int = 1) -> None:
        g = self.g
        g.poke("sl_n", 1)
        g.poke_bytes(g.labels["sl_c"], [col])
        g.poke_bytes(g.labels["sl_r"], [row])
        g.poke_bytes(g.labels["sl_a"], [length | (direction << 4) | (horizontal << 6)])

    def test_a_jump_onto_one_makes_it_leave_and_a_long_fall_kills(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(1, 12, [T["WALL"]] * 7)
        g.put_tiles(11, 12, [T["WALL"]] * 3)
        g.put_tiles(1, 20, [T["WALL"]] * 30)  # 8 tiles down: more than 7
        self.arm(11, 12, 3, 0)
        self.stand(24, 12 * 8 - 16)
        g.step(FIRE | RIGHT)
        g.run_until(lambda g: g.mode == DYING, limit=160, every=1)
        self.assertEqual(g.mode, DYING)
        self.assertGreater(g.bss("sl_c", 1)[0], 11)

    def test_the_scrape_is_noise_with_a_low_thrum_and_a_knock(self) -> None:
        fx = self.rom("slide_fx", 16 * 8)
        frames = [fx[i * 8 : i * 8 + 8] for i in range(16)]
        for f in frames[:12]:
            self.assertEqual(f[1] & 0xF0, 0x80, "voice 1 is white noise: the grit")
        self.assertTrue(all(f[3] & 0xF0 == 0xC0 for f in frames[:12] if f[3]), "voice 2 is the low buzz")
        self.assertTrue(all(f[5] & 0xF0 == 0xA0 for f in frames if f[5]), "voice 3 is a pure low knock")
        self.assertNotEqual(frames[0][5], 0, "a knock as it is shoved")
        self.assertEqual(frames[2][5], 0, "and none in the body")
        body = frames[2:10]
        self.assertGreater(len({f[1] & 0x0F for f in body}), 3, "the grit is uneven, so the loop does not tick")
        tail = [f[1] & 0x0F for f in frames[10:]]
        self.assertEqual(tail, sorted(tail, reverse=True), "the tail fades")

    def test_a_moving_platform_scrapes_until_it_stops(self) -> None:
        """The scrape starts on the first step, its body repeats for as long as the platform keeps stepping, and the
        tail runs out after it stops (at the screen edge, 25 steps away: longer than the sound)."""
        g = self.g
        fx = self.rom("slide_fx", 16 * 8)
        self.arena()
        g.put_tiles(1, 12, [T["WALL"]] * 7)
        g.put_tiles(11, 12, [T["WALL"]] * 3)
        g.put_tiles(1, 14, [T["WALL"]] * 30)  # a short fall: he lives
        self.arm(11, 12, 3, 0)
        self.stand(24, 12 * 8 - 16)
        g.step(FIRE | RIGHT)
        g.run_until(lambda g: g.sndk == 4, limit=160, every=1)
        self.assertEqual((g.sndk, g.sndp), (4, 1), "the first frame of the shove, on the frame of the first step")
        self.assertEqual(self.pokey(), fx[:8], "the shove")
        pos, frames = [g.bss("sl_c", 1)[0]], []
        while g.bss("sl_c", 1)[0] < 36 and g.mode == PLAY:
            g.idle()
            pos.append(g.bss("sl_c", 1)[0])
            frames.append((g.sndk, g.sndp))
        self.assertEqual(pos, sorted(pos), "it only goes one way")
        self.assertTrue(all(k == 4 and 1 <= p <= 10 for k, p in frames), f"still scraping, in the body: {frames}")
        self.assertGreater(len(frames), 16, "the platform went on longer than the whole sound")
        g.run_until(lambda g: g.sndk == 0, limit=40, every=1)
        self.assertEqual(self.pokey(), bytes(8), "silent once the tail has run out")

    def test_a_dot_is_not_cut_off_by_the_scrape(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(4, 12, [T["WALL"]] * 4)
        self.arm(4, 12, 4, 0)
        g.poke("sndk", 1)  # a dot is sounding
        g.poke("sndp", 0)
        g.idle()
        self.assertEqual(g.sndk, 1)
        g.poke_bytes(g.labels["sl_a"], [4 | 0x40 | 0x80])  # moving right
        g.idle(2)
        self.assertEqual(g.sndk, 1, "the dot finishes first")
        self.assertGreater(g.bss("sl_c", 1)[0], 4, "while the platform is already moving")
        g.run_until(lambda g: g.sndk == 4, limit=30, every=1)

    def test_a_short_fall_after_it_leaves_is_not_death(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(1, 12, [T["WALL"]] * 7)
        g.put_tiles(11, 12, [T["WALL"]] * 3)
        g.put_tiles(1, 14, [T["WALL"]] * 30)  # 2 tiles down
        self.arm(11, 12, 3, 0)
        self.stand(24, 12 * 8 - 16)
        g.step(FIRE | RIGHT)
        g.run_until(lambda g: g.state == GROUND or g.mode == DYING, limit=160, every=1)
        self.assertEqual(g.mode, PLAY)
        self.assertEqual((g.py, g.state), (14 * 8 - 16, GROUND))

    def test_walking_or_jumping_off_does_not_move_it(self) -> None:
        g = self.g
        self.arena()
        self.arm(4, 23, 4, 0)
        self.stand(16)
        g.run(8, RIGHT)
        self.assertEqual(g.bss("sl_c", 1)[0], 4)
        g.step(FIRE | RIGHT)
        g.run_until(lambda g: g.state == GROUND, limit=80, every=1)
        self.assertEqual(g.bss("sl_c", 1)[0], 4)


if __name__ == "__main__":
    import unittest

    unittest.main()


@needs_emulator
class ButtonsAndFalling(Arena):
    """The link layer (README.md): the tables the level loader fills are poked by hand here, the entries at $1FC0."""

    ENTRIES = 0x1FC0

    def link(self, buttons, entries=(), parts=()) -> None:
        """buttons: (column, row, length, group); entries: (type, group, a, b, c); parts: (column, row, width, height)."""
        g = self.g
        g.poke("bl_n", 0)  # (the level the arena sits in has blades: they redraw their rows every frame)
        g.poke("lk_nb", len(buttons))
        for name, i in (("lk_c", 0), ("lk_r", 1), ("lk_l", 2), ("lk_g", 3)):
            g.poke_bytes(g.labels[name], [b[i] for b in buttons])
        g.poke_bytes(g.labels["lk_d"], [0] * 8)
        data = [v for t, grp, a, b, c in entries for v in ((t << 4) | grp, a, b, c)]
        g.poke_bytes(self.ENTRIES, data or [0])
        g.poke("lk_nl", len(entries))
        g.poke_bytes(g.labels["lk_p"], [self.ENTRIES & 255, self.ENTRIES >> 8])
        g.poke("gv_n", len(parts))
        for name, i in (("gv_c", 0), ("gv_r", 1), ("gv_w", 2), ("gv_h", 3)):
            g.poke_bytes(g.labels[name], [p[i] for p in parts])
        g.poke_bytes(g.labels["gv_on"], [0] * 8)

    def down(self, i: int = 0) -> int:
        return self.g.bss("lk_d", 8)[i]

    def test_a_button_is_down_while_he_stands_on_it_and_sets_off_its_bombs_once(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(10, 23, [T["BUTTON"]] * 3)
        g.put_tiles(20, 15, [T["EXPLOSIVE"]] * 3)
        self.link([(10, 23, 3, 0)], [(0, 0, 20, 15, 3)])
        self.stand(8)
        g.run(3)
        self.assertEqual(self.down(), 0)
        self.stand(44)
        g.step()
        self.assertEqual(self.down(), 1)
        self.assertEqual([g.tile(c, 23) for c in range(10, 13)], [T["BUTTON_DOWN"]] * 3, "the whole run shows it")
        self.assertEqual(sum(1 for p in g.bss("tt_ph", 8) if p != 0xFF), 3, "all three bombs have a fuse")
        g.poke_bytes(g.labels["tt_ph"], [0xFF] * 8)  # (put the fuses out: a second press sets nothing off while he stays)
        g.run(10)
        self.assertEqual(sum(1 for p in g.bss("tt_ph", 8) if p != 0xFF), 0)
        self.stand(80)
        g.step()
        self.assertEqual(self.down(), 0)
        self.assertEqual([g.tile(c, 23) for c in range(10, 13)], [T["BUTTON"]] * 3, "and up again")
        self.stand(40)
        g.step()
        self.assertEqual(sum(1 for p in g.bss("tt_ph", 8) if p != 0xFF), 3, "standing on it again sets them off again")

    def test_a_button_is_not_pressed_by_a_jump_over_it_or_the_wrong_row(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(10, 23, [T["BUTTON"]] * 3)
        self.link([(10, 23, 3, 0)])
        g.poke("px", 44)
        g.poke("py", FLOOR_Y - 40)
        g.poke("state", 1)  # in the air
        g.step()
        self.assertEqual(self.down(), 0)

    def test_a_button_moves_a_sliding_platform_and_a_jump_no_longer_does(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(10, 23, [T["BUTTON"]] * 3)
        g.put_tiles(20, 12, [T["WALL"]] * 4)
        g.poke("sl_n", 1)
        g.poke_bytes(g.labels["sl_c"], [20])
        g.poke_bytes(g.labels["sl_r"], [12])
        g.poke_bytes(g.labels["sl_a"], [4 | 0x00 | 0x40])
        g.poke_bytes(g.labels["lk_sl"], [0x80])
        self.link([(10, 23, 3, 0)], [(1, 0, 0, 0, 0)])
        g.run(4)
        self.assertEqual(g.bss("sl_a", 1)[0] & 0x80, 0, "it waits for the button")
        self.stand(44)
        g.step()
        self.assertEqual(g.bss("sl_a", 1)[0] & 0x80, 0x80)
        g.run(3)
        self.assertEqual(g.bss("sl_c", 1)[0], 20 + 3)

    def test_a_released_part_falls_a_row_a_frame_as_one_piece_and_stops(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(30, 8, [T["WALL"]] * 2)
        g.put_tiles(30, 9, [T["WALL"]] * 2)
        g.put_tiles(26, 15, [T["BRICK"]] * 8)
        self.link([], [], [(30, 8, 2, 2)])
        g.run(10)
        self.assertEqual(g.tile(30, 8), T["WALL"], "it waits to be released")
        g.poke_bytes(g.labels["gv_on"], [1])
        g.step()
        self.assertEqual(g.bss("gv_r", 1)[0], 9)
        self.assertEqual((g.tile(30, 8), g.tile(31, 10)), (0, T["WALL"]))
        g.run(10)
        self.assertEqual(g.bss("gv_r", 1)[0], 13)
        self.assertEqual(g.bss("gv_on", 1)[0], 0)
        self.assertEqual([g.tile(c, r) for r in (13, 14) for c in (30, 31)], [T["WALL"]] * 4)
        self.assertEqual(g.tile(30, 12), 0)

    def test_a_part_stops_on_the_floor_and_on_an_item(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(30, 20, [T["WALL"]])
        g.put_tiles(20, 5, [T["WALL"]])
        g.put_tiles(20, 12, [T["ITEM"]])
        self.link([], [], [(30, 20, 1, 1), (20, 5, 1, 1)])
        g.poke_bytes(g.labels["gv_on"], [1, 1])
        g.run(20)
        self.assertEqual(bytes(g.bss("gv_r", 2)), bytes([22, 11]), "the floor holds one, the item the other")

    def test_a_part_coming_down_on_him_kills_him(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(8, 5, [T["WALL"]] * 2)
        self.link([], [], [(8, 5, 2, 1)])
        self.stand(8 * 4)
        g.poke_bytes(g.labels["gv_on"], [1])
        g.run(30)
        self.assertEqual(g.mode, DYING)

    def test_a_part_resting_on_a_button_holds_it_down_for_good(self) -> None:
        g = self.g
        self.arena()
        g.put_tiles(30, 8, [T["WALL"]] * 3)
        g.put_tiles(29, 15, [T["BUTTON"]] * 5)
        g.put_tiles(36, 14, [T["EXPLOSIVE"]] * 3)
        self.link([(29, 15, 5, 1)], [(2, 0, 0, 0, 0), (0, 1, 36, 14, 3)], [(30, 8, 3, 1)])
        g.poke_bytes(g.labels["gv_on"], [1])
        g.run(20)
        self.assertEqual(g.bss("gv_r", 1)[0], 14)
        self.assertEqual(self.down(0), 1)
        self.assertEqual(g.tile(31, 15), T["BUTTON_DOWN"])
        self.assertEqual(sum(1 for p in g.bss("tt_ph", 8) if p != 0xFF), 3)
        g.run(30)
        self.assertEqual(self.down(0), 1)
