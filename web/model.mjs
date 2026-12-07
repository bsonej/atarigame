// Level files as the editor sees them: text <-> a grid of map characters, and the compiled map the
// game would get (tile bytes with platform end caps and dots, the door, the start, the number of things to
// collect and the pegs).
//
// This is a port of the level parts of tools/build_assets.py (parse_level, peg_for, apply_caps, apply_dots, apply_twins); the
// tests compare the two on every shipped level, so keep them in step.

export const COLS = 40;
export const ROWS = 24;
export const MAX_PEGS = 2;
export const MAX_BLADES = 8;
export const BLADE_W = 7; // tiles in a blade hazard (BLADE_W in engine.js, build_assets.py and main.s)
export const MAX_SLIDES = 8;
export const MAX_SLIDE_LEN = 15;
/** Map character -> direction a sliding platform moves: right, left, down, up. */
export const SLIDE_DIR = { r: 0, l: 1, d: 2, u: 3 };
export const LINKS_MARK = 'links:'; // in a level file, this line starts the link layer: 24 more rows of 40 characters
export const LINK_GROUPS = 8; // the digits 1-8 (and the letters A-H for a falling part released by that group)
export const MAX_BUTTONS = 8;
export const MAX_LINKS = 24; // entries in one level's link table
export const MAX_GRAVITY = 8; // falling parts per level
export const LINK_CHARS = '.12345678ABCDEFGH';
export const LINK_TARGETS = 'Xvrlud'; // what a digit may sit on besides a button: a bomb block, a vanishing block, a sliding platform
export const GRAVITY_TILES = '#=WHS~o^}>)]{<(['; // what a falling part may be made of
export const LINK_ARM = 0; // entry types of the link table
export const LINK_SLIDE = 1;
export const LINK_FALL = 2;
export const MAX_TELEPORT_GROUP = 64; // the game's flood fill keeps one stack entry per tile of a group

/** What the server's /api/tiles describes, made handy: char -> byte, solid bytes, cap and dot families, the door. */
export function makeTables(api) {
  const chars = {};
  const solid = new Set();
  for (const t of api.tiles) {
    if (t.char) chars[t.char] = t.byte;
    if (t.solid) solid.add(t.byte);
  }
  const caps = {};
  for (const [fam, v] of Object.entries(api.caps)) caps[Number(fam)] = v;
  const byByte = {};
  for (const t of api.tiles) byByte[t.byte] = t;
  const T = {};
  for (const t of api.tiles) T[t.name] = t.byte;
  const dots = {};
  for (const [fam, v] of Object.entries(api.dots || {})) dots[Number(fam)] = v;
  const dotted = new Set(Object.values(dots));
  const twins = {};
  for (const [fam, v] of Object.entries(api.twins || {})) twins[Number(fam)] = v;
  return {
    chars, solid, caps, dots, dotted, twins, byByte, T, flags: api.flags, canon: api.canon, tiles: api.tiles,
    door: api.door || null, doorCells: api.doorCells || [], fade: api.fade || [], fadeSteps: api.fadeSteps || 16,
    palette: api.palette || null, maxCollect: api.maxCollect || 250, dissolve: api.dissolve || [],
    teleport: T.TELEPORT !== undefined && T.TELEPORT_ONCE !== undefined ? [T.TELEPORT, T.TELEPORT_ONCE] : null,
  };
}

/** A comment line: '# ' or a lone '#' or '#!' (map rows never contain spaces). */
export function isComment(line) {
  const t = line.trim();
  return t === '#' || t.startsWith('# ') || t.startsWith('#!');
}

/**
 * Split level text into its rows and the comment lines above them. `rows` is the 24 map rows, and when the file has a
 * link layer, then the line 'links:' and its 24 rows too (so one array carries the whole level: see compileLevel).
 */
export function parseLevelText(text) {
  const header = [];
  const rows = [];
  const errors = [];
  for (const line of text.split(/\r?\n/)) {
    if (line.trim() === '') continue;
    if (isComment(line)) {
      if (rows.length === 0) header.push(line);
      continue;
    }
    rows.push(line);
  }
  const at = rows.indexOf(LINKS_MARK);
  const map = at < 0 ? rows : rows.slice(0, at);
  if (map.length !== ROWS) errors.push(`has ${map.length} map rows, needs ${ROWS}`);
  map.forEach((r, i) => {
    if (r.length !== COLS) errors.push(`row ${i} is ${r.length} wide, needs ${COLS}`);
  });
  if (at >= 0) {
    if (rows.length - at - 1 !== ROWS) errors.push(`the link layer has ${rows.length - at - 1} rows, needs ${ROWS}`);
    rows.slice(at + 1).forEach((r, i) => {
      if (r.length !== COLS) errors.push(`link layer row ${i} is ${r.length} wide, needs ${COLS}`);
    });
  }
  return { rows, header, errors };
}

export function blankRows() {
  const rows = [];
  for (let r = 0; r < ROWS; r++) {
    if (r === 0) rows.push('.'.repeat(COLS));
    else if (r === ROWS - 1) rows.push('#'.repeat(COLS));
    else rows.push('W' + '.'.repeat(COLS - 2) + 'W');
  }
  rows[ROWS - 3] = 'W.@' + '.'.repeat(COLS - 4) + 'W';
  rows[ROWS - 2] = 'W' + '.'.repeat(COLS - 4) + 'D.W'; // the exit door, near the right wall
  return rows;
}

/** Level title from a header such as "# Level 4: Assembly Line. 40 columns ...". */
export function titleOf(header) {
  for (const h of header) {
    const m = /^#\s*Level\s+\S+:\s*(.+?)\.(\s|$)/.exec(h);
    if (m) return m[1];
  }
  return '';
}

// A level file's header may carry two build lines (build_assets.py level_meta is the same thing):
//   #! number: 3     where the level comes in the game: every build plays its levels from the lowest number to the highest
//   #! cart: yes     whether the cartridge has this level (the disk and the .xex always have every level)
// Without a number the level takes the last number in its file name (level12 is 12; no digits is 999); without 'cart' it is left out.
export const LEVEL_NUMBER_RE = /^\d{1,3}(\.\d{1,2})?$/; // 0 - 999.99, so a level can be slipped between two others (2.5)
export const DEFAULT_LEVEL_NUMBER = 999;

export function defaultNumber(name) {
  const found = String(name).match(/\d+/g);
  const n = found ? Number(found[found.length - 1]) : NaN;
  return found && n <= 999 ? n : DEFAULT_LEVEL_NUMBER;
}

/** {number, cart, numbered, errors} from the '#!' lines of a level's header (`numbered`: the file gives the number itself). */
export function levelMeta(header, name) {
  const meta = { number: defaultNumber(name), cart: false, numbered: false, errors: [] };
  const seen = new Set();
  for (const line of header) {
    const m = /^#!\s*(number|cart)\s*:\s*(.*?)\s*$/i.exec(line.trim());
    if (!m) continue;
    const key = m[1].toLowerCase();
    const value = m[2];
    if (seen.has(key)) meta.errors.push(`'#! ${key}:' is there twice`);
    seen.add(key);
    if (key === 'number') {
      if (LEVEL_NUMBER_RE.test(value)) Object.assign(meta, { number: Number(value), numbered: true });
      else meta.errors.push(`'#! number: ${value}' is not a number from 0 to 999.99 (at most two decimals)`);
    } else if (/^(yes|true|1)$/i.test(value)) meta.cart = true;
    else if (!/^(no|false|0)$/i.test(value)) meta.errors.push(`'#! cart: ${value}' should say yes or no`);
  }
  return meta;
}

/** The order levels are played in: by number, then by file name (numbers inside names compare as numbers). */
export function compareLevels(a, b) {
  if (a.number !== b.number) return a.number - b.number;
  const key = (n) => n.split(/(\d+)/).map((x) => (/^\d+$/.test(x) ? Number(x) : x));
  const ka = key(a.name);
  const kb = key(b.name);
  for (let i = 0; i < Math.min(ka.length, kb.length); i++) {
    if (ka[i] === kb[i]) continue;
    return typeof ka[i] === typeof kb[i] ? (ka[i] < kb[i] ? -1 : 1) : typeof ka[i] === 'number' ? -1 : 1;
  }
  return ka.length - kb.length;
}

/** `meta` is {number, cart}: when it is given the header says so. */
export function serializeLevel(rows, name, title, meta = null) {
  const num = (/\d+/.exec(name) || [name])[0];
  return (
    `# Level ${num}${title ? `: ${title}` : ''}. 40 columns x 24 rows. Row 0 is reserved for the score display.\n` +
    (meta ? `#! number: ${meta.number}\n#! cart: ${meta.cart ? 'yes' : 'no'}\n` : '') +
    '# Characters are defined in assets/tiles.txt (see the table in README.md). p = a peg (one per block)\n' +
    rows.join('\n') +
    '\n'
  );
}

/** The bytes a level takes in the cartridge's banks (build_assets.py level_size): its zero-run packed map and its tables. */
export function levelSize(compiled) {
  let packed = 0;
  const map = compiled.map.slice(0, COLS * ROWS);
  for (let i = 0; i < map.length; ) {
    if (map[i] === 0) {
      let n = 0;
      while (i < map.length && map[i] === 0 && n < 255) {
        i++;
        n++;
      }
      packed += 2;
    } else {
      packed++;
      i++;
    }
  }
  const n = (a) => (a ? a.length : 0);
  return packed + 2 + 1 + 6 * n(compiled.pegs) + 1 + 3 * n(compiled.blades) + 1 + 3 * n(compiled.slides)
    + 1 + 4 * n(compiled.buttons) + 1 + 4 * n(compiled.links) + 1 + 4 * n(compiled.gravs);
}

/**
 * Which banks of the cartridge the levels of these sizes go in, in this order, none split between two banks (build_assets.py
 * cart_pack). `limits` is {bankSize, banks, maxLevels} (the editor server's `cart`). {ok, banks, reason}.
 */
export function cartPack(sizes, limits) {
  if (sizes.length > limits.maxLevels) return { ok: false, banks: [], reason: `the game has room for ${limits.maxLevels} levels' tables in the cartridge` };
  const banks = [];
  let bank = -1;
  let used = limits.bankSize;
  for (const size of sizes) {
    if (size > limits.bankSize) return { ok: false, banks, reason: 'a level is bigger than a cartridge bank' };
    if (used + size > limits.bankSize) {
      bank++;
      used = 0;
      if (bank >= limits.banks) return { ok: false, banks, reason: `the ${limits.banks} level banks are full` };
    }
    used += size;
    banks.push(bank);
  }
  return { ok: true, banks, reason: '' };
}

/**
 * The cartridge as these levels would leave it: `levels` are {name, number, cart, size}. {count, bytes, capacity, ok, reason, bank
 * (the last bank in use)}: ok is false when the marked levels do not all fit.
 */
export function cartStatus(levels, limits) {
  const marked = levels.filter((l) => l.cart && Number.isFinite(l.size)).sort(compareLevels);
  const packed = cartPack(marked.map((l) => l.size), limits);
  return {
    count: marked.length,
    bytes: marked.reduce((t, l) => t + l.size, 0),
    capacity: limits.banks * limits.bankSize,
    ok: packed.ok,
    reason: packed.reason,
    bank: packed.banks.length ? packed.banks[packed.banks.length - 1] + 1 : 0,
  };
}

/** Put the left/right/both-ends variant on tiles whose neighbour is a different tile (screen edge = same). */
export function applyCaps(data, caps) {
  const out = data.slice();
  for (let i = 0; i < data.length; i++) {
    const variants = caps[data[i]];
    if (!variants) continue;
    const col = i % COLS;
    const left = col > 0 && data[i - 1] !== data[i];
    const right = col < COLS - 1 && i + 1 < data.length && data[i + 1] !== data[i];
    const kind = left && right ? 'LR' : left ? 'L' : right ? 'R' : null;
    if (kind && variants[kind] !== undefined) out[i] = variants[kind];
  }
  return out;
}

/** Swap each tile's twin in on every odd screen row, so art that is two tiles tall lines up in a stack (the chutes' thread). */
export function applyTwins(data, twins) {
  const out = data.slice();
  for (let i = 0; i < data.length; i++) {
    if (Math.floor(i / COLS) % 2 === 1 && data[i] in twins) out[i] = twins[data[i]];
  }
  return out;
}

/**
 * Put a dot in every second middle tile of each run of a dotted tile (the 2nd, 4th, ... tile of the run).
 * `plain` is the map before end caps, `capped` after. A tile only gets a dot when the player can stand on it:
 * the two cells above must not be solid. Mirrors apply_dots in build_assets.py.
 */
export function applyDots(plain, capped, dots, solid) {
  const out = capped.slice();
  for (let r = 3; r < ROWS; r++) {
    let c = 0;
    while (c < COLS) {
      const b = plain[r * COLS + c];
      if (!(b in dots)) {
        c++;
        continue;
      }
      const start = c;
      while (c < COLS && plain[r * COLS + c] === b) c++;
      for (let k = start + 1; k < c; k += 2) {
        const i = r * COLS + k;
        if (capped[i] !== b) continue; // an end cap, never a dot
        if (solid.has(plain[i - COLS]) || solid.has(plain[i - 2 * COLS])) continue;
        out[i] = dots[b];
      }
    }
  }
  return out;
}

/**
 * The map bytes that count as part of a platform when a peg looks along the line under its feet: every tile you can put
 * in a map except empty space, items and the exit door's pieces. Mirrors platform_bytes in build_assets.py.
 */
export function platformBytes(chars, solid, door) {
  const skip = new Set([chars['.'] ?? 0, chars['*'] ?? -1, ...(door || [])]);
  return new Set([...Object.values(chars), ...solid].filter((b) => !skip.has(b)));
}

/** A peg's start (x, y, min x, max x, direction) or an error string. Mirrors peg_for in build_assets.py: the peg sweeps the
 *  whole run of platform tiles of any kind under it; only a solid tile in its own row ends the run. */
export function pegFor(data, c, r, solid, platform = solid) {
  if (r + 1 >= ROWS || !platform.has(data[(r + 1) * COLS + c])) return { error: `peg at row ${r}, column ${c} needs a platform tile under it` };
  const free = (col) => col >= 0 && col < COLS && platform.has(data[(r + 1) * COLS + col]) && !solid.has(data[r * COLS + col]);
  let lo = c;
  let hi = c;
  while (free(lo - 1)) lo--;
  while (free(hi + 1)) hi++;
  if (lo === hi) return { error: `peg at row ${r}, column ${c} has a platform only one tile wide` };
  if (c - lo <= hi - c) return { peg: [lo * 4, r * 8, lo * 4, hi * 4, 1] };
  return { peg: [hi * 4, r * 8, lo * 4, hi * 4, 255] };
}

/**
 * The teleporters of a level: `kinds` maps cell (row * COLS + col) to the kind (0 TELEPORT, 1 TELEPORT_ONCE) of each teleport
 * tile. Teleport tiles that touch (left, right, above, below) are ONE teleporter, whatever their kinds. Returns them in
 * reading order of their first tile: [{tiles: [cells in reading order], head: cell, kinds: Set}]. Mirrors teleport_groups
 * in build_assets.py.
 */
export function teleportGroups(kinds) {
  const seen = new Set();
  const groups = [];
  for (const start of [...kinds.keys()].sort((a, b) => a - b)) {
    if (seen.has(start)) continue;
    const todo = [start];
    const tiles = [];
    seen.add(start);
    while (todo.length) {
      const i = todo.pop();
      tiles.push(i);
      const c = i % COLS;
      for (const n of [c > 0 ? i - 1 : -1, c < COLS - 1 ? i + 1 : -1, i - COLS, i + COLS]) {
        if (kinds.has(n) && !seen.has(n)) {
          seen.add(n);
          todo.push(n);
        }
      }
    }
    tiles.sort((a, b) => a - b);
    groups.push({ tiles, head: tiles[0], kinds: new Set(tiles.map((t) => kinds.get(t))) });
  }
  return groups.sort((a, b) => a.head - b.head);
}

/** What is wrong with the teleporters (mirrors teleport_problems in build_assets.py): [{msg, c, r}]. `blocked(c, r)`: a tile he cannot stand in. */
export function teleportProblems(kinds, blocked) {
  const groups = teleportGroups(kinds);
  const out = [];
  for (const g of groups) {
    const c = g.head % COLS;
    const r = Math.floor(g.head / COLS);
    if (g.kinds.size > 1) out.push({ msg: `the teleporter whose first tile is at column ${c}, row ${r} mixes the two kinds of teleport tile (all the tiles that touch must be of one kind)`, c, r });
    if (g.tiles.length > MAX_TELEPORT_GROUP) out.push({ msg: `the teleporter at column ${c}, row ${r} is ${g.tiles.length} tiles (at most ${MAX_TELEPORT_GROUP} that touch)`, c, r });
    if (r < 3 || blocked(c, r - 1) || blocked(c, r - 2)) out.push({ msg: `no room to stand on the teleporter at column ${c}, row ${r} (its first tile, where you arrive, needs two free tiles above it)`, c, r });
  }
  if (groups.length === 1) {
    const c = groups[0].head % COLS;
    const r = Math.floor(groups[0].head / COLS);
    out.push({ msg: `the teleporter at column ${c}, row ${r} is the only one: a level with teleport tiles needs at least two separate teleporters to go between`, c, r });
  }
  return out;
}

const BLADE_DIGIT = new Set('01234567');

/** Blade hazards in reading order: {c, r, off} with off null when the middle tile is B (match the first). */
export function bladeRuns(rows) {
  const runs = [];
  const problems = [];
  rows.forEach((line, r) => {
    let c = 0;
    while (c < line.length) {
      const ch = line[c];
      if (ch !== 'B' && !BLADE_DIGIT.has(ch)) {
        c++;
        continue;
      }
      const a = c;
      while (c < line.length && (line[c] === 'B' || BLADE_DIGIT.has(line[c]))) c++;
      const chunk = line.slice(a, c);
      const digits = [...chunk].map((ch, i) => (ch === 'B' ? -1 : i)).filter((i) => i >= 0);
      const where = `column ${a}, row ${r}`;
      if (r === 0) problems.push({ msg: `the blades at ${where} are on the score row`, c: a, r });
      else if (chunk.length !== BLADE_W) problems.push({ msg: `the blades at ${where} are ${chunk.length} tiles wide: blades are always ${BLADE_W} tiles`, c: a, r });
      else if (digits.length && (digits.length !== 1 || digits[0] !== BLADE_W >> 1)) problems.push({ msg: `the blades at ${where}: the delay digit goes in the middle tile (0 to 7 half-seconds, or none)`, c: a, r });
      else runs.push({ c: a, r, off: digits.length ? Number(chunk[BLADE_W >> 1]) : null });
    }
  });
  if (runs.length > MAX_BLADES) problems.push({ msg: `${runs.length} blade hazards, at most ${MAX_BLADES} per level` });
  return { runs, problems };
}

/**
 * Sliding platforms, in the order the game stores them. A horizontal line of the same character is one
 * platform (a row). A vertical line is one platform (a column). A single cell is a row of one.
 * `dir` is 0 right, 1 left, 2 down, 3 up. `horiz` is 1 when the run extends along its row.
 */
export function slideRuns(rows) {
  const seen = Array.from({ length: ROWS }, () => Array(COLS).fill(false));
  const runs = [];
  const problems = [];
  const take = (cells, horiz) => {
    const [c, r] = cells[0];
    const ch = rows[r][c];
    for (const [x, y] of cells) seen[y][x] = true;
    if (cells.some(([, y]) => y === 0)) {
      problems.push({ msg: `the sliding platform at column ${c}, row ${r} is on the score row`, c, r });
      return;
    }
    if (cells.length > MAX_SLIDE_LEN) {
      problems.push({ msg: `the sliding platform at column ${c}, row ${r} is ${cells.length} tiles long: at most ${MAX_SLIDE_LEN}`, c, r });
      return;
    }
    runs.push({ c, r, len: cells.length, dir: SLIDE_DIR[ch], horiz: horiz ? 1 : 0 });
  };
  rows.forEach((line, r) => {
    let c = 0;
    while (c < COLS) {
      const ch = line[c];
      if (!(ch in SLIDE_DIR)) { c++; continue; }
      const a = c;
      while (c < COLS && line[c] === ch) c++;
      if (c - a >= 2) take(Array.from({ length: c - a }, (_, i) => [a + i, r]), true);
    }
  });
  for (let c = 0; c < COLS; c++) {
    let r = 0;
    while (r < ROWS) {
      const ch = (rows[r] || '')[c];
      if (!(ch in SLIDE_DIR) || seen[r][c]) { r++; continue; }
      const a = r;
      while (r < ROWS && (rows[r] || '')[c] === ch && !seen[r][c]) r++;
      if (r - a >= 2) take(Array.from({ length: r - a }, (_, i) => [c, a + i]), false);
    }
  }
  for (let r = 0; r < ROWS; r++) {
    const line = rows[r] || '';
    for (let c = 0; c < COLS; c++) if (line[c] in SLIDE_DIR && !seen[r][c]) take([[c, r]], true);
  }
  if (runs.length > MAX_SLIDES) problems.push({ msg: `${runs.length} sliding platforms, at most ${MAX_SLIDES} per level` });
  return { runs, problems };
}

/**
 * The link layer (build_assets.py link_layer is the same thing): which buttons there are, what each group sets off, and
 * which parts fall. `layer` is 24 rows of LINK_CHARS or null. Returns {buttons: [c, r, len, group], links: [type, group,
 * a, b, c], gravs: [c, r, w, h], linked: Set of slide indices, problems, warnings}.
 */
export function linkLayer(grid, layer, slides) {
  const out = { buttons: [], links: [], gravs: [], linked: new Set(), problems: [], warnings: [] };
  if (!layer) return out;
  const bad = (msg, c, r) => out.problems.push({ msg, c, r });
  if (layer.length !== ROWS) {
    bad(`the link layer has ${layer.length} rows, needs ${ROWS}`);
    return out;
  }
  for (let r = 0; r < ROWS; r++) {
    if (layer[r].length !== COLS) {
      bad(`link layer row ${r} is ${layer[r].length} wide, needs ${COLS}`);
      return out;
    }
    for (let c = 0; c < COLS; c++) {
      if (!LINK_CHARS.includes(layer[r][c])) {
        bad(`unknown link character '${layer[r][c]}' at row ${r}, column ${c}`, c, r);
        return out;
      }
    }
  }
  const ch = (c, r) => (grid[r] || '')[c] || '.';
  const isDigit = (x) => x >= '1' && x <= '8';
  for (let r = 0; r < ROWS; r++) {
    let c = 0;
    while (c < COLS) {
      if (ch(c, r) !== '_') { c++; continue; }
      const a = c;
      const lk = layer[r][c];
      while (c < COLS && ch(c, r) === '_' && layer[r][c] === lk) c++;
      if (isDigit(lk)) out.buttons.push([a, r, c - a, Number(lk) - 1]);
      else out.warnings.push({ msg: `the button at row ${r}, column ${a} is not linked to anything`, c: a, r });
    }
  }
  if (out.buttons.length > MAX_BUTTONS) bad(`${out.buttons.length} buttons, at most ${MAX_BUTTONS} per level`);
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      const lk = layer[r][c];
      if (isDigit(lk) && ch(c, r) !== '_' && !LINK_TARGETS.includes(ch(c, r))) {
        bad(`the link ${lk} at row ${r}, column ${c} is not on a button, a bomb block, a vanishing block or a sliding platform`, c, r);
      }
    }
    let c = 0;
    while (c < COLS) {
      const lk = layer[r][c];
      if (!(isDigit(lk) && 'Xv'.includes(ch(c, r)))) { c++; continue; }
      const a = c;
      while (c < COLS && 'Xv'.includes(ch(c, r)) && layer[r][c] === lk) c++;
      out.links.push([LINK_ARM, Number(lk) - 1, a, r, c - a]);
    }
  }
  slides.forEach((s, i) => {
    const groups = new Set();
    for (let k = 0; k < s.len; k++) {
      const lk = s.horiz ? layer[s.r][s.c + k] : layer[s.r + k][s.c];
      if (isDigit(lk)) groups.add(lk);
    }
    if (groups.size > 1) bad(`the sliding platform at column ${s.c}, row ${s.r} has more than one link number`, s.c, s.r);
    else if (groups.size) {
      out.links.push([LINK_SLIDE, Number([...groups][0]) - 1, i, 0, 0]);
      out.linked.add(i);
    }
  });
  const seen = Array.from({ length: ROWS }, () => Array(COLS).fill(false));
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      const lk = layer[r][c];
      if (!(lk >= 'A' && lk <= 'H') || seen[r][c]) continue;
      const stack = [[c, r]];
      const cells = [];
      seen[r][c] = true;
      while (stack.length) {
        const [x, y] = stack.pop();
        cells.push([x, y]);
        for (const [nx, ny] of [[x + 1, y], [x - 1, y], [x, y + 1], [x, y - 1]]) {
          if (nx >= 0 && nx < COLS && ny >= 0 && ny < ROWS && !seen[ny][nx] && layer[ny][nx] === lk) {
            seen[ny][nx] = true;
            stack.push([nx, ny]);
          }
        }
      }
      const c0 = Math.min(...cells.map((p) => p[0]));
      const c1 = Math.max(...cells.map((p) => p[0]));
      const r0 = Math.min(...cells.map((p) => p[1]));
      const r1 = Math.max(...cells.map((p) => p[1]));
      if (cells.length !== (c1 - c0 + 1) * (r1 - r0 + 1)) { bad(`the falling part at column ${c0}, row ${r0} must be a full rectangle`, c0, r0); continue; }
      const no = cells.find(([x, y]) => !GRAVITY_TILES.includes(ch(x, y)));
      if (no) { bad(`the falling part at column ${c0}, row ${r0} has a tile that cannot fall ('${ch(no[0], no[1])}' at row ${no[1]}, column ${no[0]})`, no[0], no[1]); continue; }
      if (r0 === 0) { bad(`the falling part at column ${c0}, row ${r0} is on the score row`, c0, r0); continue; }
      out.links.push([LINK_FALL, lk.charCodeAt(0) - 65, out.gravs.length, 0, 0]);
      out.gravs.push([c0, r0, c1 - c0 + 1, r1 - r0 + 1]);
    }
  }
  if (out.gravs.length > MAX_GRAVITY) bad(`${out.gravs.length} falling parts, at most ${MAX_GRAVITY} per level`);
  if (out.links.length > MAX_LINKS) bad(`${out.links.length} link entries, at most ${MAX_LINKS} per level (a bomb or vanishing block counts once for each separate run)`);
  const pressable = new Set(out.buttons.map((b) => b[3]));
  const acted = new Set(out.links.map((l) => l[1]));
  for (const [c, r, , g] of out.buttons) {
    if (!acted.has(g)) out.warnings.push({ msg: `button ${g + 1} at row ${r}, column ${c} sets nothing off`, c, r });
  }
  for (const l of out.links) {
    if (!pressable.has(l[1])) out.warnings.push({ msg: `link ${l[1] + 1} has no button`, c: l[0] === LINK_ARM ? l[2] : undefined, r: l[0] === LINK_ARM ? l[3] : undefined });
  }
  return out;
}

/** The delay each blade actually uses: an unset one copies the first blade (itself 0 when unset). */
export function bladeDelays(runs) {
  const first = runs.length && runs[0].off !== null ? runs[0].off : 0;
  return runs.map((b) => ({ c: b.c, r: b.r, off: b.off === null ? first : b.off }));
}

/**
 * Compile the character grid. Never throws: problems are returned in `errors` (the game would refuse
 * the level) and `warnings`, and whatever could be compiled still is, so the editor can keep drawing.
 */
export function compileLevel(allRows, tables) {
  const at = allRows.indexOf(LINKS_MARK);
  const rows = at < 0 ? allRows : allRows.slice(0, at);
  const layer = at < 0 ? null : allRows.slice(at + 1);
  const errors = [];
  const warnings = [];
  const data = new Array(COLS * ROWS).fill(0);
  let spawn = null;
  const starts = [];
  const pegMarks = [];
  const unknown = [];
  for (let r = 0; r < ROWS; r++) {
    const line = rows[r] || '';
    for (let c = 0; c < COLS; c++) {
      const ch = line[c] === undefined ? '.' : line[c];
      if (ch === '@') {
        starts.push([c, r]);
        continue;
      }
      if (ch === 'p' || ch === 'q') {
        pegMarks.push([c, r, ch === 'q' ? 1 : 0]);
        continue;
      }
      if (ch in SLIDE_DIR) {
        data[r * COLS + c] = tables.chars['#']; // the same brick as a normal platform; the trap is that it slides
        continue;
      }
      if (BLADE_DIGIT.has(ch)) {
        data[r * COLS + c] = tables.chars.B || 0;
        continue;
      }
      if (!(ch in tables.chars)) {
        unknown.push([c, r, ch]);
        continue;
      }
      data[r * COLS + c] = tables.chars[ch];
    }
  }
  for (const [c, r, ch] of unknown) errors.push({ msg: `unknown character '${ch}' at row ${r}, column ${c}`, c, r });
  if (starts.length === 0) errors.push({ msg: "no '@' player start" });
  else spawn = starts[0];
  if (starts.length > 1) errors.push({ msg: `more than one '@' start (second at row ${starts[1][1]}, column ${starts[1][0]})`, c: starts[1][0], r: starts[1][1] });
  const bladesFound = bladeRuns(rows);
  errors.push(...bladesFound.problems);
  const blades = bladeDelays(bladesFound.runs);
  const slidesFound = slideRuns(rows);
  errors.push(...slidesFound.problems);
  const linksFound = linkLayer(rows, layer, slidesFound.runs);
  errors.push(...linksFound.problems);
  const warningsLink = linksFound.warnings;
  const slides = slidesFound.runs.map((s, i) => ({ ...s, linked: linksFound.linked.has(i) ? 1 : 0 }));
  const itemByte = tables.chars['*'];
  const stars = data.filter((b) => b === itemByte).length;
  if (stars === 0) errors.push({ msg: "no items ('*') to collect" });
  const doors = [];
  if (tables.door) {
    const cells = tables.doorCells; // [column, rows up] of each of the door's six tiles from its bottom left one
    for (let i = 0; i < COLS * ROWS; i++) {
      if (data[i] !== tables.door[0]) continue;
      const c = i % COLS;
      const r = Math.floor(i / COLS);
      const blocked = c + 1 >= COLS || r < 3 || cells.slice(1).some(([dc, dr]) => data[i + dc - dr * COLS] !== 0);
      if (blocked) errors.push({ msg: `the door at row ${r}, column ${c} needs an empty space above and to the right of it (2 columns by 3 rows, not touching the score row or the screen edge)`, c, r });
      else doors.push([c, r]);
    }
    if (doors.length === 0 && !errors.some((e) => e.msg.startsWith('the door'))) errors.push({ msg: "no exit door ('D')" });
    for (const [c, r] of doors) cells.forEach(([dc, dr], k) => { data[(r - dr) * COLS + c + dc] = tables.door[k]; });
  }
  if (tables.teleport) {
    const kinds = new Map();
    data.forEach((b, i) => {
      if (b === tables.teleport[0]) kinds.set(i, 0);
      else if (b === tables.teleport[1]) kinds.set(i, 1);
    });
    const blockedBy = new Set(tables.solid);
    if ('^' in tables.chars) blockedBy.add(tables.chars['^']);
    errors.push(...teleportProblems(kinds, (c, r) => blockedBy.has(data[r * COLS + c])));
  }
  const pegs = [];
  const platform = platformBytes(tables.chars, tables.solid, tables.door);
  for (const [c, r, kind] of pegMarks) {
    const res = pegFor(data, c, r, tables.solid, platform);
    if (res.error) errors.push({ msg: res.error, c, r });
    else pegs.push([...res.peg, kind]);
  }
  if (pegMarks.length > MAX_PEGS) errors.push({ msg: `${pegMarks.length} pegs, at most ${MAX_PEGS} per level` });
  let map = applyCaps(data, tables.caps);
  // no dot where standing to eat it would put the player in spikes
  const blocking = new Set(tables.solid);
  if ('^' in tables.chars) blocking.add(tables.chars['^']);
  map = applyDots(data, map, tables.dots, blocking);
  const dots = map.filter((b) => tables.dotted.has(b)).length;
  map = applyTwins(map, tables.twins);
  const items = stars + dots; // everything to collect before the door opens
  if (items > tables.maxCollect) errors.push({ msg: `${stars} items and ${dots} dots is too much to collect (at most ${tables.maxCollect} in all)` });
  // the game's loader copies whole pages
  while (map.length < 1024) map.push(0);
  // advice, not errors
  if (spawn) {
    const [sc, sr] = spawn;
    if (sr + 2 >= ROWS) warnings.push({ msg: 'the player starts below the floor', c: sc, r: sr });
    else {
      const t = tables.byByte[tables.canon[data[(sr + 2) * COLS + sc]]];
      if (!t || !(t.solid || t.oneway)) warnings.push({ msg: 'the player starts in mid-air (nothing to stand on two tiles below the @)', c: sc, r: sr });
    }
  }
  warnings.push(...warningsLink);
  return {
    map, spawn, items, stars, dots, doors, pegs, errors, warnings, pegMarks, starts, blades, slides,
    bladesRaw: bladesFound.runs, // as the file gives them: an unset delay stays null, which the game stores as 255 (the disk builder)
    buttons: linksFound.buttons, links: linksFound.links, gravs: linksFound.gravs,
  };
}
