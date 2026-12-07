import { BLADE_W } from './model.mjs';

// What the palette offers: single tiles, the two markers that are not tiles (player start, peg), the eraser,
// and "stamps" - ready-made arrangements (a stair, a belt, a block for a peg to patrol) dropped in one go.
//
// Tiles are named as in assets/tiles.txt. A test checks that every tile with a map character is offered
// here, so a new tile added to the game cannot be forgotten by the editor.

export const GROUPS = [
  {
    title: 'Platforms',
    items: [
      { kind: 'tile', name: 'BRICK', tip: 'Platform: solid. A dot is put in every second middle tile for the player to eat' },
      { kind: 'tile', name: 'WALL', tip: 'Wall: solid, no end caps, no dots' },
      { kind: 'tile', name: 'PLATFORM', tip: 'Thin platform: one-way. Jump up through it, land on top. Has dots too' },
      { kind: 'tile', name: 'ICE', tip: 'Ice: slow to start, slow to stop, slides far' },
      { kind: 'tile', name: 'ROLLER', tip: 'Roller: like ice, but grips sooner' },
    ],
  },
  {
    title: 'Sliding platforms',
    items: [
      { kind: 'slide', ch: 'r', name: 'SLIDE_R', arrow: '→', tip: 'Slides right. Looks like a normal platform until a jump is about to land on it: then the whole run steps right, one tile a frame, and the landing is gone. Walking on it, or jumping off it, leaves it put. A fall of more than 7 tiles afterwards is death, the same as any other fall' },
      { kind: 'slide', ch: 'l', name: 'SLIDE_L', arrow: '←', tip: 'Slides left, one tile a frame, when a jump is about to come down on it. Otherwise it is a solid platform' },
      { kind: 'slide', ch: 'u', name: 'SLIDE_U', arrow: '↑', tip: 'Slides up, one tile a frame, when a jump is about to come down on it. Otherwise it is a solid platform' },
      { kind: 'slide', ch: 'd', name: 'SLIDE_D', arrow: '↓', tip: 'Slides down, one tile a frame, when a jump is about to come down on it. Otherwise it is a solid platform' },
    ],
  },
  {
    title: 'Teleports',
    items: [
      { kind: 'tile', name: 'TELEPORT', tip: 'Teleport: a solid pad (no dots). Teleport tiles that touch are ONE teleporter. Stand on it for 1 second and you dissolve and are rebuilt on the next teleporter (in reading order: top to bottom, then left to right, by each one\'s first tile; the last goes back to the first), standing on its first tile, which needs two free tiles above it. A level with teleports needs at least 2 teleporters; do not join the two kinds. Step off an arrival pad before it can be used again' },
      { kind: 'tile', name: 'TELEPORT_ONCE', tip: 'One-use teleport (dashed glow): works like a teleport, but one way only. After you teleport away from it the whole pad turns into plain brick and is out of the order. You can still arrive on it while it is unused' },
    ],
  },
  {
    title: 'Conveyor belts, right',
    items: [
      { kind: 'tile', name: 'CONV_R_SLOW', tip: 'Belt right, slow' },
      { kind: 'tile', name: 'CONV_R', tip: 'Belt right, normal' },
      { kind: 'tile', name: 'CONV_R_FAST', tip: 'Belt right, fast' },
      { kind: 'tile', name: 'CONV_R_ACC', tip: 'Belt right, accelerating: starts slow, gains speed' },
    ],
  },
  {
    title: 'Conveyor belts, left',
    items: [
      { kind: 'tile', name: 'CONV_L_SLOW', tip: 'Belt left, slow' },
      { kind: 'tile', name: 'CONV_L', tip: 'Belt left, normal' },
      { kind: 'tile', name: 'CONV_L_FAST', tip: 'Belt left, fast' },
      { kind: 'tile', name: 'CONV_L_ACC', tip: 'Belt left, accelerating' },
    ],
  },
  {
    title: 'Climb and slide',
    items: [
      { kind: 'tile', name: 'LADDER', tip: 'Ladder: climb with up and down' },
      { kind: 'tile', name: 'STAIR', tip: 'Step: a thin ledge to jump up onto (you can walk straight past it and jump up through it)' },
      { kind: 'tile', name: 'SLIDE_R', tip: 'Chute down: a vertical screw. Walk into it (from a floor it replaces, at the top) and it carries you down to its end, joystick ignored. Not solid and nothing stands on it: in the air you pass straight through. Stack it into a single-wide column; no diagonals, nothing beside it' },
      { kind: 'tile', name: 'SLIDE_L', tip: 'Chute up: press up while you are on it and it carries you to the top, where you hop out onto the platform beside the top. Walking onto it without pressing up is just a walk along the platform. Single-wide column, no diagonals' },
    ],
  },
  {
    title: 'Hazards',
    items: [
      { kind: 'tile', name: 'SPIKE', tip: 'Spikes: deadly' },
      { kind: 'tile', name: 'EXPLOSIVE', tip: 'Bomb block: explodes about a second after you step on it' },
      { kind: 'tile', name: 'VANISH', tip: 'Vanishing block: goes after you step on it, comes back later' },
      { kind: 'peg', tip: 'Peg: stand it on a block; it patrols the block, faces the way it is going, and pushes you off the end' },
      { kind: 'lpeg', tip: 'Laser peg: patrols like a peg. Blue, and the picture faces the way it is going. Moving toward you on its line, it fires a red bolt for a fifth of a second' },
    ],
  },
  {
    title: 'Buttons and falling',
    items: [
      { kind: 'tile', name: 'BUTTON', tip: 'Button: draw it any length. Walk onto it, or let a falling part land on it, and it sets off whatever you link it to. When you finish drawing one the editor asks you to click what it sets off: a bomb block, a vanishing block or a sliding platform (click it), or ordinary blocks that fall (drag a box over them). A falling part stays down on a button for good; you must step off' },
      { kind: 'link', tip: 'Link tool: click a button to choose again what it sets off. Click a linked thing again to unlink it' },
    ],
  },
  {
    title: 'Level',
    items: [
      { kind: 'tile', name: 'ITEM', tip: 'Item: collect these and all the dots to open the door' },
      { kind: 'tile', name: 'DOOR_BL', tip: 'Exit door, a police box 2 tiles wide and 3 tall (one per level; this is its bottom left tile, stand it on a platform with room above and to the right). It appears when everything is collected' },
      { kind: 'start', tip: 'Player start (one per level)' },
      { kind: 'erase', tip: 'Eraser (also: right mouse button)' },
    ],
  },
];

/** The exit door's six tiles, bottom left first, and where each goes (column, rows up) from the bottom left one. */
export const DOOR_NAMES = ['DOOR_BL', 'DOOR_BR', 'DOOR_ML', 'DOOR_MR', 'DOOR_TL', 'DOOR_TR'];
export const DOOR_CELLS = [[0, 0], [1, 0], [0, 1], [1, 1], [0, 2], [1, 2]];

const row = (name, n) => Array.from({ length: n }, (_, i) => [i, 0, name]);
const diag = (name, n, rising) => Array.from({ length: n }, (_, i) => [i, rising ? n - 1 - i : i, name]);

export const STAMPS = [
  { label: 'Platform', cells: row('BRICK', 8), tip: '8 platform tiles in a row (end caps and dots come by themselves)' },
  { label: 'Thin platform', cells: row('PLATFORM', 8), tip: '8 one-way platform tiles' },
  { label: 'Wall', cells: Array.from({ length: 6 }, (_, i) => [0, i, 'WALL']), tip: 'A wall 6 tiles tall' },
  { label: 'Belt right', cells: row('CONV_R', 8), tip: '8 belt tiles moving right' },
  { label: 'Belt left', cells: row('CONV_L', 8), tip: '8 belt tiles moving left' },
  { label: 'Ice', cells: row('ICE', 8), tip: '8 ice tiles' },
  { label: 'Roller', cells: row('ROLLER', 8), tip: '8 roller tiles' },
  { label: 'Trampoline', cells: row('TRAMPOLINE', 6), tip: 'One trampoline, always 6 tiles, dropped as a single piece. It is not painted one tile at a time' },
  { label: 'Blades', cells: row('BLADE', BLADE_W), tip: `One blade hazard, always ${BLADE_W} tiles. Triangles close from both ends; touching one kills. Open, there is room to fall through between them, and that landing is safe from any height. Put it in the row he walks through, over a floor. [ and ] on it set a delay in half-seconds after the first blade; with none, it matches the first` },
  { label: 'Button', cells: row('BUTTON', 4), tip: '4 button tiles: any length works. The editor then asks what it sets off' },
  { label: 'Teleport', cells: row('TELEPORT', 3), tip: '3 teleport tiles = one teleporter. You need at least two teleporters in a level (a second stamp elsewhere); tiles that touch are one teleporter' },
  { label: 'One-use teleport', cells: row('TELEPORT_ONCE', 3), tip: '3 one-use teleport tiles = one teleporter that turns into brick after you leave by it' },
  { label: 'Bombs', cells: row('EXPLOSIVE', 4), tip: '4 bomb blocks: setting one off chains to its neighbours' },
  { label: 'Vanishing', cells: row('VANISH', 4), tip: '4 vanishing blocks' },
  { label: 'Ladder', cells: Array.from({ length: 5 }, (_, i) => [0, i, 'LADDER']), tip: 'A ladder 5 tiles tall' },
  { label: 'Stairs up right', cells: diag('STAIR', 4, true), tip: 'Steps rising to the right: jump up each one' },
  { label: 'Stairs up left', cells: diag('STAIR', 4, false), tip: 'Steps rising to the left' },
  { label: 'Chute down', cells: Array.from({ length: 3 }, (_, i) => [0, i, 'SLIDE_R']), tip: 'A down chute 3 tiles tall (a single-wide column: put it through a gap in the floor, with room to land below)' },
  { label: 'Chute up', cells: Array.from({ length: 3 }, (_, i) => [0, i, 'SLIDE_L']), tip: 'An up chute 3 tiles tall: press up on it to ride to the top, which should be level with the platform you hop out onto. Without up it is a walk' },
  { label: 'Peg block', cells: [...row('BRICK', 8).map(([c, , n]) => [c, 1, n]), [1, 0, 'PEG']], tip: 'A block with a peg on it that patrols to the far end' },
  { label: 'Laser peg', cells: [...row('BRICK', 8).map(([c, , n]) => [c, 1, n]), [1, 0, 'LPEG']], tip: 'A block with a laser peg. It faces the way it patrols and fires a short red bolt along its line' },
  { label: 'Items', cells: Array.from({ length: 5 }, (_, i) => [i * 2, 0, 'ITEM']), tip: '5 items, a tile apart' },
];

export const SLIDE_CHAR = { SLIDE_R: 'r', SLIDE_L: 'l', SLIDE_U: 'u', SLIDE_D: 'd' };
export const SLIDE_NAME = { r: 'SLIDE_R', l: 'SLIDE_L', u: 'SLIDE_U', d: 'SLIDE_D' };
export const SLIDE_ARROW = { r: '→', l: '←', u: '↑', d: '↓' };

/** Every tile name the palette and stamps can place (the test uses this). */
export function offeredTiles() {
  const names = new Set();
  for (const g of GROUPS) for (const it of g.items) if (it.kind === 'tile') names.add(it.name);
  for (const s of STAMPS) for (const [, , n] of s.cells) names.add(n);
  return names;
}

/** True when these stamp cells are one trampoline: six tiles in a row, and nothing else. */
export function isTrampolinePiece(cells) {
  if (!cells || cells.length !== 6) return false;
  const cols = cells.map(([dc, dr, name]) => (dr === 0 && name === 'TRAMPOLINE' ? dc : NaN)).sort((a, b) => a - b);
  return cols.every((dc, i) => dc === i);
}
export function trampolineSpan(row, c) {
  if (!row || row[c] !== 'T') return null;
  let a = c;
  let b = c;
  while (a > 0 && row[a - 1] === 'T') a--;
  while (b + 1 < row.length && row[b + 1] === 'T') b++;
  return [a, b];
}

/**
 * Grow a selection so a trampoline is taken whole. Any selected cell of a run pulls in the rest of that run,
 * including tiles that were outside the rectangle.
 */
export function absorbTrampolines(grid, sel) {
  let { c0, r0, c1, r1 } = sel;
  let grew = true;
  while (grew) {
    grew = false;
    for (let r = r0; r <= r1; r++) {
      for (let c = c0; c <= c1; c++) {
        const span = trampolineSpan(grid[r], c);
        if (!span) continue;
        if (span[0] < c0) {
          c0 = span[0];
          grew = true;
        }
        if (span[1] > c1) {
          c1 = span[1];
          grew = true;
        }
      }
    }
  }
  return { c0, r0, c1, r1 };
}

const bladeChar = (ch) => ch === 'B' || (ch >= '0' && ch <= '7');

/** The run of blade tiles containing column c, or null. A digit 0-7 is the delay in the middle tile. */
export function bladeSpan(row, c) {
  if (!row || !bladeChar(row[c])) return null;
  let a = c;
  let b = c;
  while (a > 0 && bladeChar(row[a - 1])) a--;
  while (b + 1 < row.length && bladeChar(row[b + 1])) b++;
  return [a, b];
}

export function isBladePiece(cells) {
  if (!cells || cells.length !== BLADE_W) return false;
  const cols = cells.map(([dc, dr, name]) => (dr === 0 && name === 'BLADE' ? dc : NaN)).sort((a, b) => a - b);
  return cols.every((dc, i) => dc === i);
}

export function absorbBlades(grid, sel) {
  let { c0, r0, c1, r1 } = sel;
  let grew = true;
  while (grew) {
    grew = false;
    for (let r = r0; r <= r1; r++) {
      for (let c = c0; c <= c1; c++) {
        const span = bladeSpan(grid[r], c);
        if (!span) continue;
        if (span[0] < c0) {
          c0 = span[0];
          grew = true;
        }
        if (span[1] > c1) {
          c1 = span[1];
          grew = true;
        }
      }
    }
  }
  return { c0, r0, c1, r1 };
}

/**
 * A little scene of the playfield for a palette swatch: the part in place, as it looks in the game (end caps,
 * dots, and the part on something to stand on). 4 columns by 3 rows of [column, row, tile name].
 */
export const SCENE_W = 4;
export const SCENE_H = 3;
export function sceneFor(item) {
  const floor = (r) => row('BRICK', SCENE_W).map(([c, , n]) => [c, r, n]);
  const name = item.name;
  switch (name) {
    case 'WALL': return [[1, 0, name], [1, 1, name], [1, 2, name]];
    case 'LADDER': return [[1, 0, name], [1, 1, name], [1, 2, name]];
    case 'STAIR': return [[0, 2, name], [1, 1, name], [2, 0, name]];
    case 'SLIDE_R':
    case 'SLIDE_L': return [[1, 0, name], [1, 1, name], [1, 2, name]];
    case 'SPIKE': return [...floor(2), [1, 1, name], [2, 1, name]];
    case 'ITEM': return [...floor(2), [1, 1, name]];
    case 'DOOR_BL': return DOOR_CELLS.map(([dc, dr], k) => [1 + dc, 2 - dr, DOOR_NAMES[k]]);
    default: return row(name, SCENE_W).map(([c, , n]) => [c, 1, n]);
  }
}

/**
 * Lay tiles out in a pane `width` pixels wide. `pin`, when passed, is one of `tiles` and keeps the
 * position it was given (only clamped so it stays inside the pane). The others, in array order, take
 * the first free spot that does not overlap it or each other. Mutates every tile's x and y.
 * Returns the height the pane needs.
 */
export function packAround(width, tiles, pin, gap = 6) {
  const placed = [];
  if (pin) {
    pin.x = Math.min(Math.max(0, pin.x), Math.max(0, width - pin.w));
    pin.y = Math.max(0, pin.y);
    placed.push(pin);
  }
  for (const tile of tiles) {
    if (tile === pin) continue;
    const spot = firstFreeSpot(Math.max(width, tile.w), tile.w, tile.h, placed, gap);
    tile.x = spot.x;
    tile.y = spot.y;
    placed.push(tile);
  }
  return placed.reduce((max, tile) => Math.max(max, tile.y + tile.h), 0);
}

function firstFreeSpot(width, w, h, placed, gap) {
  const ys = [0];
  for (const tile of placed) {
    ys.push(tile.y);
    ys.push(tile.y + tile.h + gap);
  }
  ys.sort((a, b) => a - b);
  let previous = -1;
  for (const y of ys) {
    if (y - previous < 0.5) continue;
    previous = y;
    let x = 0;
    for (let guard = 0; guard < 40 && x <= width - w; guard++) {
      const hit = placed.find((tile) => overlaps(x, y, w, h, tile, gap));
      if (!hit) return { x, y };
      const next = hit.x + hit.w + gap;
      x = next > x ? next : x + gap;
    }
  }
  return { x: 0, y: placed.reduce((max, tile) => Math.max(max, tile.y + tile.h + gap), 0) };
}

function overlaps(x, y, w, h, tile, gap) {
  return x < tile.x + tile.w + gap && x + w + gap > tile.x && y < tile.y + tile.h + gap && y + h + gap > tile.y;
}

/**
 * Open a gap around `focus` without lining anyone up in rows.
 * Tiles keep the positions they already have. Only `focus` and the tiles it crowds
 * (and the tiles those then crowd) move, just enough to leave `gap` pixels between
 * them. When `hold` is false, `focus` shares that move and then sits in the space
 * between its nearest neighbours on each side. Returns the height the pane needs.
 */
export function makeRoom(width, tiles, focus, gap = 8, hold = false) {
  if (focus) {
    focus.x = Math.min(Math.max(0, focus.x), Math.max(0, width - focus.w));
    focus.y = Math.max(0, focus.y);
  }
  const active = new Set(focus ? [focus] : tiles);
  for (let pass = 0; pass < 24; pass++) {
    let moved = false;
    for (let i = 0; i < tiles.length; i++) {
      for (let j = i + 1; j < tiles.length; j++) {
        const a = tiles[i];
        const b = tiles[j];
        if (!active.has(a) && !active.has(b)) continue;
        if (!crowded(a, b, gap)) continue;
        active.add(a);
        active.add(b);
        if (separatePair(a, b, gap, focus)) moved = true;
      }
    }
    for (const tile of tiles) clampTile(tile, width);
    if (focus && hold) {
      focus.x = Math.min(Math.max(0, focus.x), Math.max(0, width - focus.w));
      focus.y = Math.max(0, focus.y);
    }
    if (!moved) break;
  }
  // Neighbours that are already against the pane cannot give any more ground, so the moved tile
  // takes the rest of the gap instead of staying on top of them.
  if (focus) {
    for (let pass = 0; pass < 8; pass++) {
      let moved = false;
      for (const other of tiles) {
        if (other === focus || !crowded(focus, other, gap)) continue;
        if (separatePair(focus, other, gap, other)) moved = true;
      }
      clampTile(focus, width);
      if (!moved) break;
    }
  }
  if (focus && !hold) {
    const droppedX = focus.x;
    const droppedY = focus.y;
    spaceEvenly(focus, tiles, gap);
    // A small settle into the gap. Never walk the tile across the pane to force a row.
    focus.x = Math.min(droppedX + gap, Math.max(droppedX - gap, focus.x));
    focus.y = Math.min(droppedY + gap, Math.max(droppedY - gap, focus.y));
  }
  if (focus) clampTile(focus, width);
  return tiles.reduce((max, tile) => Math.max(max, tile.y + tile.h), 0);
}

function crowded(a, b, gap) {
  const overlapX = (a.w + b.w) / 2 + gap - Math.abs((a.x + a.w / 2) - (b.x + b.w / 2));
  const overlapY = (a.h + b.h) / 2 + gap - Math.abs((a.y + a.h / 2) - (b.y + b.h / 2));
  return overlapX > 0.5 && overlapY > 0.5;
}

function separatePair(a, b, gap, fixed) {
  const dx = (a.x + a.w / 2) - (b.x + b.w / 2);
  const dy = (a.y + a.h / 2) - (b.y + b.h / 2);
  const overlapX = (a.w + b.w) / 2 + gap - Math.abs(dx);
  const overlapY = (a.h + b.h) / 2 + gap - Math.abs(dy);
  // Still within reach on both axes: slide apart diagonally so the gap is left, right, above, and below,
  // rather than shoving one tile straight into the next row or column.
  if (overlapX <= 0.5 || overlapY <= 0.5) return false;
  const signX = Math.sign(dx) || (a === fixed ? -1 : 1);
  const signY = Math.sign(dy) || (a === fixed ? -1 : 1);
  const shareA = b === fixed ? 1 : a === fixed ? 0 : 0.5;
  const shareB = a === fixed ? 1 : b === fixed ? 0 : 0.5;
  a.x += signX * overlapX * shareA;
  b.x -= signX * overlapX * shareB;
  a.y += signY * overlapY * shareA;
  b.y -= signY * overlapY * shareB;
  return true;
}

function clampTile(tile, width) {
  tile.x = Math.min(Math.max(0, tile.x), Math.max(0, width - tile.w));
  tile.y = Math.max(0, tile.y);
}

/** Sit `tile` a gap away from the nearest neighbour on each side, without pulling it toward far ones. */
function spaceEvenly(tile, tiles, gap) {
  const side = nearestSides(tile, tiles);
  tile.x = spaced(tile.x, tile.w, side.left, side.right, gap);
  tile.y = spaced(tile.y, tile.h, side.up, side.down, gap);
}

function spaced(pos, size, before, after, gap) {
  if (before != null && after != null) {
    const room = after - before;
    if (room >= size + 2 * gap) {
      const lo = before + gap;
      const hi = after - gap - size;
      return Math.min(hi, Math.max(lo, pos));
    }
    return before + (room - size) / 2;
  }
  if (before != null && pos < before + gap) return before + gap;
  if (after != null && pos + size > after - gap) return after - gap - size;
  return pos;
}

function nearestSides(tile, tiles) {
  let left = null;
  let right = null;
  let up = null;
  let down = null;
  for (const other of tiles) {
    if (other === tile) continue;
    const beside = tile.y < other.y + other.h && other.y < tile.y + tile.h;
    const stacked = tile.x < other.x + other.w && other.x < tile.x + tile.w;
    if (beside) {
      const edge = other.x + other.w;
      if (edge <= tile.x + tile.w / 2 && (left == null || edge > left)) left = edge;
      if (other.x >= tile.x + tile.w / 2 && (right == null || other.x < right)) right = other.x;
    }
    if (stacked) {
      const edge = other.y + other.h;
      if (edge <= tile.y + tile.h / 2 && (up == null || edge > up)) up = edge;
      if (other.y >= tile.y + tile.h / 2 && (down == null || other.y < down)) down = other.y;
    }
  }
  return { left, right, up, down };
}
