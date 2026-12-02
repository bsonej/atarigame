// The level editor: drag parts from the palette onto the board, test-play the level right in the page, and
// save it as assets/levels/<name>.txt for the real game to pick up (task build / task run-map).

import { COLS, ROWS, makeTables, parseLevelText, compileLevel, serializeLevel, titleOf, blankRows, applyCaps, applyDots, applyTwins, BLADE_W, LINKS_MARK, GRAVITY_TILES } from './model.mjs';
import { Game, MODE, JOY, STATE, BLADE_PIC, bladeFrame } from './engine.js';
import { Atlas, COLORS, applyPlayerColours, bobFloat, cellSize, drawMap, drawTile, drawSprite, drawPlayer, drawHud, dissolveFrame, drawSuds, PEG_SHAPE, PEG_SHAPE_R } from './render.js';
import { GROUPS, STAMPS, DOOR_NAMES, DOOR_CELLS, SCENE_W, SCENE_H, sceneFor, trampolineSpan, absorbTrampolines, isTrampolinePiece, bladeSpan, absorbBlades, isBladePiece, SLIDE_CHAR, SLIDE_NAME, SLIDE_ARROW } from './palette.js';

const $ = (id) => document.getElementById(id);
const DRAFT_KEY = 'factoryEditor.draft';
const NAME_RE = /^[a-z][a-z0-9_]{0,39}$/;

let tables;
let atlas;
let sprites = [];
let ctx;
const canvas = $('board');

const S = {
  grid: [], // grid[r][c] = map character
  links: [], // links[r][c] = the link layer's character over that cell ('.' none, 1-8 a link group, A-H a part that falls when group 1-8 goes down)
  link: null, // {group}: choosing what a button sets off
  name: 'level6',
  title: '',
  loaded: null, // the text on disk when the level was loaded or last saved ('' for a new one)
  levels: [],
  brush: null,
  tool: 'brush', // brush | select
  zoom: 3,
  gridOn: true,
  hover: null,
  stroke: null,
  sel: null, // {c0, r0, c1, r1}
  move: null, // dragging the selection
  undo: [],
  redo: [],
  compiled: null,
  serverIssues: [],
  flash: null,
  mode: 'edit',
  play: null,
  server: true,
  dpr: 1,
  tick: 0,
};

// ------------------------------------------------------------------------------------------------
// server

// The live editor talks to the Python server. The published copy (GitHub Pages) has no server, so a failed
// request falls back to the snapshot in data/, which export_pages.py writes. Writes have nothing to fall back to.
let staticCopy = false;

async function call(path, method = 'GET', body = null) {
  let res = null;
  try {
    res = await fetch(`/api/${path}`, {
      method,
      headers: { 'X-Editor': '1', 'Content-Type': 'application/json' },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    res = null; // the server is not there
  }
  if (res && res.ok) return res.json();
  // No server: the request failed outright (opened from a file, or a dead port), or the host answered 404 because it has no
  // /api/ at all (GitHub Pages does: a 404 page, not a refused connection).
  if ((!res || res.status === 404) && method === 'GET') {
    const file = await fetch(new URL(`data/${path}.json`, import.meta.url)).catch(() => null);
    if (file && file.ok) {
      staticCopy = true;
      return file.json();
    }
  }
  if (!res || (staticCopy && (res.status === 404 || res.status === 405))) {
    throw new Error(method === 'GET'
      ? 'the editor server is not running'
      : 'This is the published copy. Saving, checks and the emulator only work in the local editor (task editor).');
  }
  const data = await res.json().catch(() => ({}));
  throw new Error(data.error || `${res.status} ${res.statusText}`);
}

// ------------------------------------------------------------------------------------------------
// the level in memory

const hasLinks = () => S.links.some((r) => r.some((ch) => ch !== '.'));
// The rows the level compiles and saves from: the map, then (only when something is linked) 'links:' and the link layer.
const text = () => {
  const rows = S.grid.map((r) => r.join(''));
  return hasLinks() ? [...rows, LINKS_MARK, ...S.links.map((r) => r.join(''))] : rows;
};
const snapshot = () => text().join('\n');
const inside = (c, r) => c >= 0 && c < COLS && r >= 1 && r < ROWS;
const charOf = (name) => SLIDE_CHAR[name] || (name === 'PEG' ? 'p' : name === 'LPEG' ? 'q' : name === 'START' ? '@' : tables.tiles.find((t) => t.name === name).char);
const brushName = (b) => (b.kind === 'tile' ? b.name : b.kind === 'peg' ? 'PEG' : b.kind === 'lpeg' ? 'LPEG' : b.kind === 'slide' ? b.name : b.kind === 'start' ? 'START' : 'ERASE');
// The towel faces left: its face is the outer column with the one blank pixel. Any peg keeps it while it points left. Pointing right, the right three columns of the cell turn over in place, so the face is on the right.
const pegLook = (kind, dir) => ({ shape: (dir & 0xff) === 1 ? PEG_SHAPE_R : PEG_SHAPE, colour: kind ? COLORS.pegBlue : COLORS.peg });

function setGridFromRows(all) {
  const warn = [];
  const at = all.indexOf(LINKS_MARK);
  const rows = at < 0 ? all : all.slice(0, at);
  const grid = [];
  const links = [];
  for (let r = 0; r < ROWS; r++) {
    const line = (rows[r] || '').padEnd(COLS, '.');
    if ((rows[r] || '').length > COLS) warn.push(`row ${r} was longer than ${COLS} columns and was cut`);
    grid.push(line.slice(0, COLS).split(''));
    links.push(((at < 0 ? '' : all[at + 1 + r]) || '').padEnd(COLS, '.').slice(0, COLS).split(''));
  }
  if (rows.length !== ROWS) warn.push(`the file had ${rows.length} map rows; it now has ${ROWS}`);
  S.grid = grid;
  S.links = links;
  S.link = null;
  return warn;
}

/** Where this level would sit among the game's levels (natural order of the file names): it sets the row hues. */
function levelIndex() {
  const key = (n) => n.split(/(\d+)/).map((x) => (/^\d+$/.test(x) ? Number(x) : x));
  const cmp = (a, b) => {
    const ka = key(a);
    const kb = key(b);
    for (let i = 0; i < Math.min(ka.length, kb.length); i++) {
      if (ka[i] === kb[i]) continue;
      return typeof ka[i] === typeof kb[i] ? (ka[i] < kb[i] ? -1 : 1) : typeof ka[i] === 'number' ? -1 : 1;
    }
    return ka.length - kb.length;
  };
  const names = S.levels.map((l) => l.name).filter((n) => n !== S.name);
  names.push(S.name);
  names.sort(cmp);
  return names.indexOf(S.name);
}

function loadLevel(name, fileText, { onDisk = true } = {}) {
  const parsed = parseLevelText(fileText);
  const warn = setGridFromRows(parsed.rows);
  S.name = name;
  S.title = titleOf(parsed.header);
  S.loaded = onDisk ? fileText : null;
  S.undo = [];
  S.redo = [];
  S.sel = null;
  S.serverIssues = [];
  changed(false);
  // Loading a saved level drops the draft. Restoring a draft must not: another tab can boot in the gap and save the file over the unsaved level.
  if (onDisk) localStorage.removeItem(DRAFT_KEY);
  if (warn.length) toast(`Loaded with changes: ${warn.join('; ')}`, 'warn');
  syncForm();
}

function changed(dirtying = true) {
  S.compiled = compileLevel(text(), tables);
  if (dirtying) saveDraft();
  updateStatus();
  scheduleCheck();
  updateButtons();
}

function isDirty() {
  if (S.loaded === null) return snapshot() !== blankRows().join('\n') || S.title !== '';
  const base = parseLevelText(S.loaded);
  return snapshot() !== base.rows.join('\n') || S.title !== titleOf(base.header);
}

function saveDraft() {
  try {
    localStorage.setItem(DRAFT_KEY, JSON.stringify({ name: S.name, title: S.title, text: serializeLevel(text(), S.name, S.title), loaded: S.loaded }));
  } catch {
    /* private mode or full: no draft */
  }
}

function pushUndo(before) {
  if (before === snapshot()) return false;
  S.undo.push(before);
  if (S.undo.length > 200) S.undo.shift();
  S.redo = [];
  changed();
  return true;
}

function restore(snap) {
  setGridFromRows(snap.split('\n'));
  changed();
}

function undo() {
  if (!S.undo.length) return;
  S.redo.push(snapshot());
  restore(S.undo.pop());
}

function redo() {
  if (!S.redo.length) return;
  S.undo.push(snapshot());
  restore(S.redo.pop());
}

// ------------------------------------------------------------------------------------------------
// painting

function setCell(c, r, ch) {
  if (!inside(c, r)) return;
  if (ch === '@') for (const row of S.grid) for (let i = 0; i < COLS; i++) if (row[i] === '@') row[i] = '.';
  if (S.grid[r][c] !== ch) S.links[r][c] = '.'; // a different part here is not what was linked
  S.grid[r][c] = ch;
}

// ------------------------------------------------------------------------------------------------
// buttons and links (the link layer: README.md). A button is a run of BUTTON tiles. Drawing one gives it the next free
// group (a digit 1-8 over each of its tiles) and the editor then waits for you to pick what it sets off: a bomb block, a
// vanishing block or a sliding platform (click it), or ordinary blocks that fall (drag a box over them, letters A-H).

const LINK_HUES = ['#ff5a5a', '#ffa23a', '#e8e23a', '#5be05b', '#3adfe0', '#4a8aff', '#b06aff', '#ff6ad0'];
const linkGroup = (ch) => (ch >= '1' && ch <= '8' ? ch.charCodeAt(0) - 49 : ch >= 'A' && ch <= 'H' ? ch.charCodeAt(0) - 65 : -1);
const isButtonCell = (c, r) => c >= 0 && c < COLS && S.grid[r][c] === '_';

function freeGroup() {
  const used = new Set(S.links.flat().map(linkGroup));
  for (let g = 0; g < 8; g++) if (!used.has(g)) return g;
  return -1;
}

/** After an edit: new button tiles next to a linked button join its group; any other unlinked run gets the next free group. Returns the last new group, or null. */
function autoLinkButtons() {
  for (let grew = true; grew;) {
    grew = false;
    for (let r = 1; r < ROWS; r++) {
      for (let c = 0; c < COLS; c++) {
        if (!isButtonCell(c, r) || S.links[r][c] !== '.') continue;
        const side = [c - 1, c + 1].find((x) => isButtonCell(x, r) && S.links[r][x] >= '1' && S.links[r][x] <= '8');
        if (side === undefined) continue;
        S.links[r][c] = S.links[r][side];
        grew = true;
      }
    }
  }
  let fresh = null;
  for (let r = 1; r < ROWS; r++) {
    let c = 0;
    while (c < COLS) {
      if (!isButtonCell(c, r) || S.links[r][c] !== '.') { c++; continue; }
      const a = c;
      while (c < COLS && isButtonCell(c, r) && S.links[r][c] === '.') c++;
      const g = freeGroup();
      if (g < 0) {
        toast('A level has at most 8 links: this button is not linked to anything.', 'warn');
        continue;
      }
      for (let x = a; x < c; x++) S.links[r][x] = String(g + 1);
      fresh = g;
    }
  }
  return fresh;
}

function startLinking(group) {
  S.link = { group };
  S.sel = null;
  updateStatus();
}

function slideAt(c, r) {
  return S.compiled.slides.find((s) => (s.horiz ? r === s.r && c >= s.c && c < s.c + s.len : c === s.c && r >= s.r && r < s.r + s.len));
}

/** The cells a click on (c, r) links, with the character to put over them; null if there is nothing there to link. */
function linkTarget(c, r) {
  const ch = S.grid[r][c];
  const g = S.link.group;
  const run = (ok) => {
    let a = c;
    while (a > 0 && ok(a - 1)) a--;
    const cells = [];
    for (let x = a; x < COLS && ok(x); x++) cells.push([x, r]);
    return cells;
  };
  if (ch === 'X' || ch === 'v') return { cells: run((x) => 'Xv'.includes(S.grid[r][x])), mark: String(g + 1) };
  if (SLIDE_NAME[ch]) {
    const s = slideAt(c, r);
    if (!s) return null;
    return { cells: Array.from({ length: s.len }, (_, i) => (s.horiz ? [s.c + i, s.r] : [s.c, s.r + i])), mark: String(g + 1) };
  }
  if (ch === '_') return { cells: run((x) => S.grid[r][x] === '_' && S.links[r][x] === S.links[r][c]), mark: String(g + 1) }; // another button joins this group
  if (GRAVITY_TILES.includes(ch)) return { cells: [[c, r]], mark: String.fromCharCode(65 + g) };
  return null;
}

/** The mouse went down at a and up at b while linking: a click picks a target, a drag boxes blocks that will fall. */
function linkAction(a, b) {
  const g = S.link.group;
  const before = snapshot();
  let cells;
  let mark;
  if (a[0] === b[0] && a[1] === b[1]) {
    const t = a[1] >= 1 ? linkTarget(a[0], a[1]) : null;
    if (!t) {
      toast('Click a bomb block, a vanishing block or a sliding platform. To make blocks fall, drag a box over them.', 'warn');
      return;
    }
    ({ cells, mark } = t);
  } else {
    cells = rectCells(a, b).filter(([, y]) => y >= 1);
    mark = String.fromCharCode(65 + g);
    if (!cells.every(([x, y]) => GRAVITY_TILES.includes(S.grid[y][x]))) {
      toast('A falling part is a plain rectangle of blocks that can fall (platforms, walls, ice, rollers, belts, spikes, ladders, steps). Drag over only those.', 'warn');
      return;
    }
  }
  const all = cells.every(([x, y]) => S.links[y][x] === mark);
  for (const [x, y] of cells) S.links[y][x] = all ? '.' : mark; // clicking what is already linked to this group unlinks it
  pushUndo(before);
}

/** The link tool: click a button to choose what it sets off. */
function linkTool(c, r) {
  const g = r >= 1 && isButtonCell(c, r) ? linkGroup(S.links[r][c]) : -1;
  if (g < 0) return toast('Click a button to choose what it sets off.', 'warn');
  startLinking(g);
}

/** Finish an edit: new buttons are linked, one undo step covers all of it, and a new button waits for its target. */
function commit(before) {
  const fresh = autoLinkButtons();
  if (!pushUndo(before)) changedLive();
  if (fresh !== null) startLinking(fresh);
}

function eraseAt(c, r) {
  const blades = bladeSpan(S.grid[r], c);
  if (blades) {
    for (let x = blades[0]; x <= blades[1]; x++) setCell(x, r, '.');
    return;
  }
  const span = trampolineSpan(S.grid[r], c);
  if (!span) {
    setCell(c, r, '.');
    return;
  }
  for (let x = span[0]; x <= span[1]; x++) setCell(x, r, '.'); // the whole trampoline, not one tile of it
}

function paintBrush(c, r) {
  const b = S.brush;
  if (!b) return;
  if (b.kind === 'tile') setCell(c, r, charOf(b.name));
  else if (b.kind === 'erase') eraseAt(c, r);
  else if (b.kind === 'peg') setCell(c, r, 'p');
  else if (b.kind === 'lpeg') setCell(c, r, 'q');
  else if (b.kind === 'slide') setCell(c, r, b.ch);
  else if (b.kind === 'start') setCell(c, r, '@');
}

function placeStamp(stamp, c, r) {
  if (isTrampolinePiece(stamp.cells)) {
    layTrampoline(c, r);
    return;
  }
  if (isBladePiece(stamp.cells)) {
    layBlade(c, r);
    return;
  }
  for (const [dc, dr, name] of stamp.cells) setCell(c + dc, r + dr, charOf(name));
}

/** Drop one blade hazard: exactly BLADE_W tiles, delay unset so it matches the first. A run it would join is cleared first. */
function layBlade(c, r) {
  if (r < 1 || r >= ROWS || c < 0 || c + BLADE_W > COLS) return;
  for (let x = c - 1; x <= c + BLADE_W; x++) {
    if (x < 0 || x >= COLS) continue;
    const span = bladeSpan(S.grid[r], x);
    if (!span) continue;
    for (let i = span[0]; i <= span[1]; i++) if (i < c || i >= c + BLADE_W) setCell(i, r, '.');
  }
  for (let i = 0; i < BLADE_W; i++) setCell(c + i, r, 'B');
}

const BLADE_DELAY = ['B', '0', '1', '2', '3', '4', '5', '6', '7'];

/** [ or ] on a blade: step its delay. B matches the first blade; a digit is that many half-seconds after it. */
function cycleBlade(c, r, dir) {
  const span = bladeSpan(S.grid[r], c);
  if (!span || span[1] - span[0] !== BLADE_W - 1) return false;
  const mid = span[0] + (BLADE_W >> 1);
  let i = BLADE_DELAY.indexOf(S.grid[r][mid]);
  if (i < 0) i = 0;
  setCell(mid, r, BLADE_DELAY[(i + dir + BLADE_DELAY.length) % BLADE_DELAY.length]);
  return true;
}

/** Drop one trampoline: exactly 6 tiles. A run it would join is cleared first, so it stays one piece of 6. */
function layTrampoline(c, r) {
  if (r < 1 || r >= ROWS || c < 0 || c + 6 > COLS) return;
  for (let x = c - 1; x <= c + 6; x++) {
    if (x < 0 || x >= COLS) continue;
    const span = trampolineSpan(S.grid[r], x);
    if (!span) continue;
    for (let i = span[0]; i <= span[1]; i++) if (i < c || i >= c + 6) setCell(i, r, '.');
  }
  for (let i = 0; i < 6; i++) setCell(c + i, r, 'T');
}

function line(a, b, fn) {
  let [x0, y0] = a;
  const [x1, y1] = b;
  const dx = Math.abs(x1 - x0);
  const dy = -Math.abs(y1 - y0);
  const sx = x0 < x1 ? 1 : -1;
  const sy = y0 < y1 ? 1 : -1;
  let err = dx + dy;
  for (;;) {
    fn(x0, y0);
    if (x0 === x1 && y0 === y1) break;
    const e2 = 2 * err;
    if (e2 >= dy) {
      err += dy;
      x0 += sx;
    }
    if (e2 <= dx) {
      err += dx;
      y0 += sy;
    }
  }
}

function rectCells(a, b) {
  const out = [];
  for (let r = Math.min(a[1], b[1]); r <= Math.max(a[1], b[1]); r++) for (let c = Math.min(a[0], b[0]); c <= Math.max(a[0], b[0]); c++) out.push([c, r]);
  return out;
}

function cellAt(e) {
  const rect = canvas.getBoundingClientRect();
  const cell = cellSize(S.zoom);
  return [Math.max(0, Math.min(COLS - 1, Math.floor((e.clientX - rect.left) / cell))), Math.max(0, Math.min(ROWS - 1, Math.floor((e.clientY - rect.top) / cell)))];
}

const within = (sel, c, r) => sel && c >= sel.c0 && c <= sel.c1 && r >= sel.r0 && r <= sel.r1;

canvas.addEventListener('contextmenu', (e) => e.preventDefault());

canvas.addEventListener('pointerdown', (e) => {
  if (S.mode !== 'edit') return;
  canvas.focus();
  const [c, r] = cellAt(e);
  try {
    canvas.setPointerCapture(e.pointerId);
  } catch {
    /* a synthetic pointer: nothing to capture */
  }
  const before = snapshot();
  if (S.link) {
    if (e.button === 0) S.stroke = { kind: 'link', anchor: [c, r], cur: [c, r], before };
    return;
  }
  if (S.tool === 'select' && e.button === 0) {
    if (within(S.sel, c, r)) {
      S.sel = absorbBlades(S.grid, absorbTrampolines(S.grid, S.sel));
      const cells = [];
      for (const [cc, rr] of rectCells([S.sel.c0, S.sel.r0], [S.sel.c1, S.sel.r1])) cells.push([cc - S.sel.c0, rr - S.sel.r0, S.grid[rr][cc], S.links[rr][cc]]);
      S.move = { from: [c, r], cells, copy: e.altKey, before, dc: 0, dr: 0 };
    } else {
      S.sel = { c0: c, r0: Math.max(1, r), c1: c, r1: Math.max(1, r) };
      S.stroke = { kind: 'marquee', anchor: [c, Math.max(1, r)], before };
    }
    return;
  }
  const erase = e.button === 2;
  if (!erase && S.brush && S.brush.kind === 'link') return linkTool(c, r);
  if (!erase && S.brush && S.brush.kind === 'stamp') {
    placeStamp(S.brush, c, r);
    commit(before);
    return;
  }
  S.stroke = { kind: !erase && e.shiftKey ? 'rect' : 'free', erase, anchor: [c, r], last: [c, r], before };
  if (S.stroke.kind === 'free') strokeCell(c, r);
  changedLive();
});

function strokeCell(c, r) {
  if (S.stroke.erase) eraseAt(c, r);
  else paintBrush(c, r);
}

function changedLive() {
  S.compiled = compileLevel(text(), tables);
}

canvas.addEventListener('pointermove', (e) => {
  const [c, r] = cellAt(e);
  S.hover = [c, r];
  updateStatus();
  if (S.move) {
    S.move.dc = c - S.move.from[0];
    S.move.dr = r - S.move.from[1];
  } else if (S.stroke) {
    const st = S.stroke;
    if (st.kind === 'link') st.cur = [c, r];
    else if (st.kind === 'marquee') {
      S.sel = { c0: Math.min(st.anchor[0], c), r0: Math.max(1, Math.min(st.anchor[1], r)), c1: Math.max(st.anchor[0], c), r1: Math.max(1, Math.max(st.anchor[1], r)) };
    } else if (st.kind === 'free') {
      line(st.last, [c, r], (x, y) => strokeCell(x, y));
      st.last = [c, r];
      changedLive();
    }
  }
});

canvas.addEventListener('pointerleave', () => {
  if (!S.stroke && !S.move) S.hover = null;
  updateStatus();
});

function endStroke(e) {
  const [c, r] = cellAt(e);
  if (S.move) {
    const m = S.move;
    S.move = null;
    if (m.dc || m.dr) {
      if (!m.copy) for (const [dc, dr] of m.cells) setCell(S.sel.c0 + dc, S.sel.r0 + dr, '.');
      for (const [dc, dr, ch, lk] of m.cells) {
        if (ch === '.') continue;
        const x = S.sel.c0 + dc + m.dc;
        const y = S.sel.r0 + dr + m.dr;
        setCell(x, y, ch);
        if (inside(x, y)) S.links[y][x] = lk || '.'; // its link goes with it
      }
      S.sel = { c0: S.sel.c0 + m.dc, r0: S.sel.r0 + m.dr, c1: S.sel.c1 + m.dc, r1: S.sel.r1 + m.dr };
      pushUndo(m.before);
    }
    return;
  }
  const st = S.stroke;
  if (!st) return;
  S.stroke = null;
  if (st.kind === 'link') {
    if (S.link) linkAction(st.anchor, [c, r]);
    return;
  }
  if (st.kind === 'marquee') {
    if (S.sel) S.sel = absorbBlades(S.grid, absorbTrampolines(S.grid, S.sel));
    return;
  }
  if (st.kind === 'rect') for (const [x, y] of rectCells(st.anchor, [c, r])) (st.erase ? eraseAt(x, y) : paintBrush(x, y));
  commit(st.before);
}

canvas.addEventListener('pointerup', endStroke);
canvas.addEventListener('pointercancel', endStroke);

// drag from the palette
canvas.addEventListener('dragover', (e) => {
  if (S.mode !== 'edit') return;
  e.preventDefault();
  S.hover = cellAt(e);
  updateStatus();
});
canvas.addEventListener('dragleave', () => {
  S.hover = null;
});
canvas.addEventListener('drop', (e) => {
  if (S.mode !== 'edit') return;
  e.preventDefault();
  const item = ITEMS[Number(e.dataTransfer.getData('text/plain'))];
  if (!item) return;
  selectBrush(item);
  const [c, r] = cellAt(e);
  const before = snapshot();
  if (item.kind === 'stamp') placeStamp(item, c, r);
  else paintBrush(c, r);
  commit(before);
});

// ------------------------------------------------------------------------------------------------
// selection, clipboard

function selectionStamp(cut) {
  if (!S.sel) return null;
  S.sel = absorbBlades(S.grid, absorbTrampolines(S.grid, S.sel));
  const cells = [];
  for (const [c, r] of rectCells([S.sel.c0, S.sel.r0], [S.sel.c1, S.sel.r1])) {
    const ch = S.grid[r][c];
    if (ch === '.' || ch === '@') continue;
    const t = SLIDE_NAME[ch] || (ch === 'p' ? 'PEG' : ch === 'q' ? 'LPEG' : tables.tiles.find((x) => x.char === ch)?.name);
    if (t) cells.push([c - S.sel.c0, r - S.sel.r0, t]);
  }
  if (cut) {
    const before = snapshot();
    for (const [c, r] of rectCells([S.sel.c0, S.sel.r0], [S.sel.c1, S.sel.r1])) {
      if (S.grid[r][c] === '@') continue;
      S.grid[r][c] = '.';
      S.links[r][c] = '.';
    }
    pushUndo(before);
  }
  return cells.length ? { kind: 'stamp', label: 'Clipboard', cells, tip: 'What you copied: click to paste' } : null;
}

function clearSelection() {
  if (!S.sel) return;
  S.sel = absorbBlades(S.grid, absorbTrampolines(S.grid, S.sel));
  const before = snapshot();
  for (const [c, r] of rectCells([S.sel.c0, S.sel.r0], [S.sel.c1, S.sel.r1])) {
    S.grid[r][c] = '.';
    S.links[r][c] = '.';
  }
  pushUndo(before);
}

// ------------------------------------------------------------------------------------------------
// the palette

const ITEMS = [];

/**
 * A picture of some tiles as they look in the game: compiled the way the asset tool does it (end caps, dots), coloured
 * row by row like the playfield (`baseRow` is the screen row whose hue the top row of the picture gets, so the
 * swatches are as colourful as the board), on black.
 * @param cells [column, row, tile name or 'PEG'] from the picture's top left
 */
function sceneCanvas(cells, w, h, cell, baseRow) {
  const cv = document.createElement('canvas');
  cv.width = w * cell;
  cv.height = h * cell;
  const g = cv.getContext('2d');
  g.imageSmoothingEnabled = false;
  g.fillStyle = COLORS.bg;
  g.fillRect(0, 0, cv.width, cv.height);
  const at = (c, r) => (r + 8) * COLS + c + 10; // somewhere in the middle of a map, clear of the screen edges
  const data = new Array(COLS * ROWS).fill(0);
  for (const [c, r, name] of cells) if (name !== 'PEG' && name !== 'LPEG') data[at(c, r)] = tables.T[name];
  let map = applyCaps(data, tables.caps);
  map = applyDots(data, map, tables.dots, tables.solid);
  map = applyTwins(map, tables.twins);
  atlas.levelIndex = 0;
  for (let r = 0; r < h; r++)
    for (let c = 0; c < w; c++) {
      const b = map[at(c, r)];
      if (b) drawTile(g, atlas, b, c * cell, r * cell, cell, 1, baseRow + r);
    }
  for (const [c, r, name] of cells) if (name === 'PEG' || name === 'LPEG') {
    const look = pegLook(name === 'LPEG', 255);
    drawSprite(g, look.shape, c * 4, r * 8, cell, look.colour, 8, 8);
  }
  return cv;
}

let swatchRow = 1;

function iconFor(item, size) {
  const baseRow = 1 + ((swatchRow += 3) % 18); // a different hue for each swatch, stepping round the rainbow
  const cell = size / SCENE_W;
  if (item.kind === 'tile') return sceneCanvas(sceneFor(item), SCENE_W, SCENE_H, cell, baseRow);
  const cv = sceneCanvas([], SCENE_W, SCENE_H, cell, baseRow);
  const g = cv.getContext('2d');
  if (item.kind === 'slide') {
    const sc = sceneCanvas([[0, 1, 'BRICK'], [1, 1, 'BRICK'], [2, 1, 'BRICK'], [3, 1, 'BRICK']], SCENE_W, SCENE_H, cell, baseRow);
    const g = sc.getContext('2d');
    g.fillStyle = '#fff';
    g.font = `bold ${cell}px sans-serif`;
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    g.fillText(item.arrow, (SCENE_W * cell) / 2, cell * 1.5);
    return sc;
  }
  if (item.kind === 'peg' || item.kind === 'lpeg') {
    const mark = item.kind === 'lpeg' ? 'LPEG' : 'PEG';
    return sceneCanvas([[0, 1, 'BRICK'], [1, 1, 'BRICK'], [2, 1, 'BRICK'], [3, 1, 'BRICK'], [1, 0, mark]], SCENE_W, SCENE_H, cell, baseRow);
  }
  if (item.kind === 'link') {
    const sc = sceneCanvas([[0, 2, 'BUTTON'], [1, 2, 'BUTTON'], [2, 2, 'BUTTON'], [3, 2, 'BUTTON']], SCENE_W, SCENE_H, cell, baseRow);
    const g = sc.getContext('2d');
    g.fillStyle = '#fff';
    g.font = `bold ${cell * 0.9}px sans-serif`;
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    g.fillText('link', (SCENE_W * cell) / 2, cell * 1.1);
    return sc;
  }
  if (item.kind === 'start') {
    const sc = sceneCanvas([[0, 2, 'BRICK'], [1, 2, 'BRICK'], [2, 2, 'BRICK'], [3, 2, 'BRICK']], SCENE_W, SCENE_H, cell, baseRow);
    drawPlayer(sc.getContext('2d'), sprites[0], 6, 0, cell, COLORS.player, 16, COLORS.eye, 0, COLORS.third); // the swatch is only an icon: no room above him for the float
    return sc;
  }
  if (item.kind === 'erase') {
    g.strokeStyle = '#c55';
    g.lineWidth = 3;
    const w = cv.width;
    const h = cv.height;
    g.strokeRect(6, 6, w - 12, h - 12);
    g.beginPath();
    g.moveTo(6, 6);
    g.lineTo(w - 6, h - 6);
    g.stroke();
  }
  return cv;
}

function stampPreview(stamp) {
  const w = Math.max(...stamp.cells.map((c) => c[0])) + 1;
  const h = Math.max(...stamp.cells.map((c) => c[1])) + 1;
  return sceneCanvas(stamp.cells, w, h, 12, 1 + ((swatchRow += 3) % 18));
}

function addItem(item) {
  item.id = ITEMS.length;
  ITEMS.push(item);
  return item;
}

function buildPalette() {
  const root = $('palette');
  root.textContent = '';
  const make = (item, node) => {
    node.className = 'pal-item';
    node.setAttribute('role', 'button');
    node.tabIndex = 0;
    node.draggable = true;
    node.title = item.tip || '';
    node.setAttribute('aria-label', item.label || item.tip || item.name || item.kind);
    node.dataset.item = item.id;
    node.addEventListener('click', () => selectBrush(item));
    node.addEventListener('dragstart', (e) => {
      e.dataTransfer.setData('text/plain', String(item.id));
      e.dataTransfer.effectAllowed = 'copy';
      const img = node.querySelector('canvas');
      if (img) e.dataTransfer.setDragImage(img, 8, 8);
      selectBrush(item);
    });
    return node;
  };
  for (const g of GROUPS) {
    const h = document.createElement('h3');
    h.textContent = g.title;
    root.append(h);
    const box = document.createElement('div');
    box.className = 'pal-grid';
    for (const it of g.items) {
      addItem(it);
      const btn = make(it, document.createElement('div'));
      btn.append(iconFor(it, 64));
      box.append(btn);
    }
    root.append(box);
  }
  const h = document.createElement('h3');
  h.textContent = 'Ready-made (drag or click, then click the board)';
  root.append(h);
  const box = document.createElement('div');
  box.className = 'pal-stamps';
  for (const st of STAMPS) {
    st.kind = 'stamp';
    addItem(st);
    const btn = make(st, document.createElement('div'));
    btn.classList.add('stamp');
    btn.append(stampPreview(st));
    const label = document.createElement('span');
    label.textContent = st.label;
    btn.append(label);
    box.append(btn);
  }
  root.append(box);
  selectBrush(ITEMS[0]);
}

function selectBrush(item) {
  S.brush = item;
  S.link = null;
  S.tool = 'brush';
  document.querySelectorAll('.pal-item').forEach((n) => n.classList.toggle('selected', Number(n.dataset.item) === item.id));
  updateTools();
  updateStatus();
}

function updateTools() {
  $('tool-brush').classList.toggle('on', S.tool === 'brush');
  $('tool-select').classList.toggle('on', S.tool === 'select');
  canvas.style.cursor = S.tool === 'select' ? 'crosshair' : 'cell';
}

// ------------------------------------------------------------------------------------------------
// checking the level

let checkTimer = null;
function scheduleCheck() {
  clearTimeout(checkTimer);
  if (!S.server) return;
  checkTimer = setTimeout(async () => {
    try {
      const res = await call('check', 'POST', { text: serializeLevel(text(), S.name, S.title) });
      S.serverIssues = [...res.errors.map((m) => ({ msg: m, level: 'error' })), ...res.problems.map((m) => ({ msg: m, level: 'warn' }))];
      renderIssues();
    } catch {
      /* the server went away: keep the local checks */
    }
  }, 500);
}

function locate(msg) {
  let m = /column (\d+), row (\d+)/.exec(msg);
  if (m) return [Number(m[1]), Number(m[2])];
  m = /row (\d+), column (\d+)/.exec(msg);
  if (m) return [Number(m[2]), Number(m[1])];
  return null;
}

// The list is rebuilt only when the level or the server's answer is a new object: the editor asks for it every frame.
let issueCache = { comp: null, server: null, list: [] };

function issues() {
  const comp = S.compiled;
  if (issueCache.comp === comp && issueCache.server === S.serverIssues) return issueCache.list;
  const out = [];
  for (const e of comp.errors) out.push({ msg: e.msg, level: 'error', at: e.c !== undefined ? [e.c, e.r] : null });
  for (const w of comp.warnings) out.push({ msg: w.msg, level: 'warn', at: [w.c, w.r] });
  const seen = new Set(out.map((o) => o.msg));
  for (const s of S.serverIssues) {
    if (seen.has(s.msg)) continue;
    if (s.level === 'error' && comp.errors.length) continue; // the same thing, worded by the asset tool
    out.push({ ...s, at: locate(s.msg) });
  }
  issueCache = { comp, server: S.serverIssues, list: out };
  return out;
}

function renderIssues() {
  const list = $('issues');
  list.textContent = '';
  const all = issues();
  const errors = all.filter((i) => i.level === 'error').length;
  const comp = S.compiled;
  $('summary').textContent = `${comp.stars} item${comp.stars === 1 ? '' : 's'}, ${comp.dots} dot${comp.dots === 1 ? '' : 's'}, ${comp.pegs.length} peg${comp.pegs.length === 1 ? '' : 's'}`;
  $('verdict').className = errors ? 'bad' : all.length ? 'meh' : 'good';
  $('verdict').textContent = errors ? `${errors} problem${errors === 1 ? '' : 's'} to fix before saving` : all.length ? 'Can be saved; check the notes below' : 'Looks good';
  for (const i of all) {
    const li = document.createElement('li');
    li.className = i.level;
    li.textContent = i.msg;
    if (i.at) {
      li.classList.add('link');
      li.title = 'Click to find it on the board';
      li.addEventListener('click', () => {
        S.flash = { c: i.at[0], r: i.at[1], until: performance.now() + 1800 };
      });
    }
    list.append(li);
  }
  if (!all.length) {
    const li = document.createElement('li');
    li.className = 'ok';
    li.textContent = 'Every item, dot and the door look reachable (approximately) and the level compiles.';
    list.append(li);
  }
}

// ------------------------------------------------------------------------------------------------
// drawing the editor view

function sizeCanvas() {
  const cell = cellSize(S.zoom);
  const dpr = Math.max(1, Math.round(window.devicePixelRatio || 1));
  S.dpr = dpr;
  canvas.width = COLS * cell * dpr;
  canvas.height = ROWS * cell * dpr;
  canvas.style.width = `${COLS * cell}px`;
  canvas.style.height = `${ROWS * cell}px`;
}

function drawSlideArrows(g, slides, cell) {
  if (!slides || !slides.length) return;
  g.fillStyle = '#fff';
  g.font = `bold ${cell * 0.7}px sans-serif`;
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  for (const s of slides) {
    const arrow = ['→', '←', '↓', '↑'][s.dir];
    for (let i = 0; i < s.len; i++) {
      const c = s.horiz ? s.c + i : s.c;
      const r = s.horiz ? s.r : s.r + i;
      g.fillText(arrow, c * cell + cell / 2, r * cell + cell / 2);
    }
  }
  g.textAlign = 'left';
}

/** The link layer over the board: a tint per group, the digit on what a button sets off and the letter (with an arrow) on what falls. */
function drawLinks(cell) {
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.font = `bold ${cell * 0.6}px sans-serif`;
  for (let r = 1; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      const lk = S.links[r][c];
      const g = linkGroup(lk);
      if (g < 0) continue;
      const hue = LINK_HUES[g];
      const active = S.link && S.link.group === g;
      ctx.globalAlpha = active ? 0.45 : 0.28;
      ctx.fillStyle = hue;
      ctx.fillRect(c * cell, r * cell, cell, cell);
      ctx.globalAlpha = 1;
      ctx.strokeStyle = hue;
      ctx.lineWidth = active ? 2 : 1;
      ctx.strokeRect(c * cell + 0.5, r * cell + 0.5, cell - 1, cell - 1);
      ctx.fillStyle = '#fff';
      ctx.fillText(lk >= 'A' ? `↓${g + 1}` : String(g + 1), c * cell + cell / 2, r * cell + cell / 2);
    }
  }
  ctx.textAlign = 'left';
  if (!S.link) return;
  const st = S.stroke;
  if (st && st.kind === 'link' && (st.anchor[0] !== st.cur[0] || st.anchor[1] !== st.cur[1])) {
    const [x0, y0, x1, y1] = [Math.min(st.anchor[0], st.cur[0]), Math.min(st.anchor[1], st.cur[1]), Math.max(st.anchor[0], st.cur[0]), Math.max(st.anchor[1], st.cur[1])];
    ctx.strokeStyle = LINK_HUES[S.link.group];
    ctx.lineWidth = 2;
    ctx.setLineDash([6, 4]);
    ctx.strokeRect(x0 * cell, y0 * cell, (x1 - x0 + 1) * cell, (y1 - y0 + 1) * cell);
    ctx.setLineDash([]);
  }
  ctx.fillStyle = 'rgba(0,0,0,0.8)';
  ctx.fillRect(0, 0, COLS * cell, cell);
  ctx.fillStyle = LINK_HUES[S.link.group];
  ctx.font = `bold ${cell * 0.5}px sans-serif`;
  ctx.textBaseline = 'middle';
  ctx.fillText(`Button ${S.link.group + 1}: click what it sets off, or drag a box over blocks to make them fall. Enter or Esc when done.`, 6, cell / 2);
}

function drawEditor() {
  const cell = cellSize(S.zoom);
  const comp = S.compiled;
  atlas.levelIndex = levelIndex();
  ctx.setTransform(S.dpr, 0, 0, S.dpr, 0, 0);
  ctx.imageSmoothingEnabled = false;
  drawMap(ctx, atlas, comp.map, cell);
  paintBlades(cell);
  // row 0 belongs to the score display
  ctx.fillStyle = '#16161c';
  ctx.fillRect(0, 0, COLS * cell, cell);
  ctx.globalAlpha = 0.55;
  drawHud(ctx, cell, { score: 0, level: Number((/\d+/.exec(S.name) || [0])[0]), lives: 3, left: comp.items });
  ctx.globalAlpha = 1;
  // pegs and their runs
  drawSlideArrows(ctx, comp.slides, cell);
  for (const [x, y, min, max, dir, kind] of comp.pegs) {
    const look = pegLook(kind, dir);
    ctx.fillStyle = kind ? 'rgba(70,140,255,0.16)' : 'rgba(255,90,74,0.16)';
    ctx.fillRect((min / 4) * cell, (y / 8) * cell, ((max - min) / 4 + 1) * cell, cell);
    drawSprite(ctx, look.shape, x, y, cell, look.colour, 8, 8);
  }
  for (const [c, r, kind] of comp.pegMarks) {
    if (comp.errors.some((e) => e.c === c && e.r === r)) {
      ctx.fillStyle = 'rgba(255,60,60,0.5)';
      ctx.fillRect(c * cell, r * cell, cell, cell);
      ctx.fillStyle = '#fff';
      ctx.font = `bold ${cell * 0.8}px monospace`;
      ctx.textBaseline = 'middle';
      ctx.textAlign = 'center';
      ctx.fillText(kind ? 'q' : 'p', c * cell + cell / 2, r * cell + cell / 2);
      ctx.textAlign = 'left';
    }
  }
  if (comp.spawn) drawPlayer(ctx, sprites[0], comp.spawn[0] * 4, comp.spawn[1] * 8, cell);
  // grid
  if (S.gridOn) {
    ctx.strokeStyle = 'rgba(255,255,255,0.10)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let c = 0; c <= COLS; c++) {
      ctx.moveTo(c * cell + 0.5, 0);
      ctx.lineTo(c * cell + 0.5, ROWS * cell);
    }
    for (let r = 0; r <= ROWS; r++) {
      ctx.moveTo(0, r * cell + 0.5);
      ctx.lineTo(COLS * cell, r * cell + 0.5);
    }
    ctx.stroke();
  }
  // problems
  const marked = issues().filter((i) => i.at);
  ctx.lineWidth = 2;
  ctx.strokeStyle = '#ff5050';
  for (const i of marked) if (i.level === 'error') ctx.strokeRect(i.at[0] * cell + 1, i.at[1] * cell + 1, cell - 2, cell - 2);
  ctx.strokeStyle = '#ffc040';
  for (const i of marked) if (i.level === 'warn') ctx.strokeRect(i.at[0] * cell + 1, i.at[1] * cell + 1, cell - 2, cell - 2);
  if (S.flash && performance.now() < S.flash.until) {
    const on = Math.floor(performance.now() / 150) % 2 === 0;
    ctx.strokeStyle = on ? '#fff' : '#35f';
    ctx.lineWidth = 3;
    ctx.strokeRect(S.flash.c * cell - 3, S.flash.r * cell - 3, cell + 6, cell + 6);
  }
  drawLinks(cell);
  drawGhost(cell);
  if (S.sel) {
    const { c0, r0, c1, r1 } = S.sel;
    ctx.strokeStyle = '#4af';
    ctx.fillStyle = 'rgba(70,170,255,0.15)';
    ctx.lineWidth = 2;
    ctx.setLineDash([6, 4]);
    ctx.fillRect(c0 * cell, r0 * cell, (c1 - c0 + 1) * cell, (r1 - r0 + 1) * cell);
    ctx.strokeRect(c0 * cell, r0 * cell, (c1 - c0 + 1) * cell, (r1 - r0 + 1) * cell);
    ctx.setLineDash([]);
    if (S.move && (S.move.dc || S.move.dr)) {
      for (const [dc, dr, ch] of S.move.cells) {
        const b = ch === '.' ? 0 : ch === 'p' || ch === 'q' || ch === '@' ? 0 : SLIDE_NAME[ch] ? tables.chars['#'] : tables.chars[ch];
        if (b) drawTile(ctx, atlas, b, (c0 + dc + S.move.dc) * cell, (r0 + dr + S.move.dr) * cell, cell, 0.7);
      }
    }
  }
}

function paintBlades(cell) {
  if (!tables.T.BLADE) return;
  const clock = Math.floor(S.tick / 5); // S.tick is 20ms, so 5 ticks is a tenth of a second
  for (const b of S.compiled.blades) {
    const pic = BLADE_PIC[bladeFrame(clock, b.off)];
    for (let i = 0; i < BLADE_W; i++) drawTile(ctx, atlas, pic[i] ? tables.T[pic[i]] : 0, (b.c + i) * cell, b.r * cell, cell, 1);
  }
}

function drawGhost(cell) {
  if (!S.hover || S.mode !== 'edit' || S.tool !== 'brush' || S.move || S.link || (S.brush && S.brush.kind === 'link')) return;
  const [c, r] = S.hover;
  const b = S.brush;
  if (!b) return;
  const put = (cc, rr, name) => {
    if (!inside(cc, rr)) return;
    if (name === 'PEG' || name === 'LPEG') {
      const look = pegLook(name === 'LPEG', 255);
      drawSprite(ctx, look.shape, cc * 4, rr * 8, cell, name === 'LPEG' ? 'rgba(80,150,255,0.75)' : 'rgba(255,90,74,0.7)', 8, 8);
    }
    else if (SLIDE_CHAR[name]) {
      drawTile(ctx, atlas, tables.T.BRICK, cc * cell, rr * cell, cell, 0.65);
      ctx.fillStyle = '#fff';
      ctx.font = `bold ${cell * 0.7}px sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(SLIDE_ARROW[SLIDE_CHAR[name]], cc * cell + cell / 2, rr * cell + cell / 2);
      ctx.textAlign = 'left';
    }
    else if (name === 'START') drawPlayer(ctx, sprites[0], cc * 4, rr * 8, cell, 'rgba(255,170,200,0.75)', 16, 'rgba(255,255,255,0.75)', undefined, 'rgba(90,150,255,0.75)');
    else if (name === 'ERASE') {
      ctx.fillStyle = 'rgba(255,255,255,0.2)';
      ctx.fillRect(cc * cell, rr * cell, cell, cell);
    } else if (name === 'DOOR_BL') {
      DOOR_CELLS.forEach(([dc, dr], k) => inside(cc + dc, rr - dr) && drawTile(ctx, atlas, tables.T[DOOR_NAMES[k]], (cc + dc) * cell, (rr - dr) * cell, cell, 0.65));
    } else drawTile(ctx, atlas, tables.T[name], cc * cell, rr * cell, cell, 0.65);
  };
  if (S.stroke && S.stroke.kind === 'rect') {
    for (const [x, y] of rectCells(S.stroke.anchor, [c, r])) put(x, y, S.stroke.erase ? 'ERASE' : brushName(b));
    return;
  }
  if (b.kind === 'stamp' && isBladePiece(b.cells)) {
    BLADE_PIC[0].forEach((name, i) => inside(c + i, r) && drawTile(ctx, atlas, name ? tables.T[name] : 0, (c + i) * cell, r * cell, cell, 0.65));
  } else if (b.kind === 'stamp') for (const [dc, dr, n] of b.cells) put(c + dc, r + dr, n);
  else if (b.kind === 'erase') {
    const blades = bladeSpan(S.grid[r], c);
    const span = blades || trampolineSpan(S.grid[r], c);
    if (span) for (let x = span[0]; x <= span[1]; x++) put(x, r, 'ERASE');
    else put(c, r, 'ERASE');
  } else put(c, r, brushName(b));
  ctx.strokeStyle = 'rgba(255,255,255,0.6)';
  ctx.lineWidth = 1;
  ctx.strokeRect(c * cell + 0.5, r * cell + 0.5, cell - 1, cell - 1);
}

// ------------------------------------------------------------------------------------------------
// play test

const KEYS = {
  ArrowUp: JOY.UP, w: JOY.UP, W: JOY.UP,
  ArrowDown: JOY.DOWN, s: JOY.DOWN, S: JOY.DOWN,
  ArrowLeft: JOY.LEFT, a: JOY.LEFT, A: JOY.LEFT,
  ArrowRight: JOY.RIGHT, d: JOY.RIGHT, D: JOY.RIGHT,
  ' ': JOY.FIRE, z: JOY.FIRE, Z: JOY.FIRE, x: JOY.FIRE, X: JOY.FIRE,
};
const held = new Set();

function startPlay(fromHover = false) {
  const comp = S.compiled;
  S.link = null;
  if (comp.errors.length) {
    toast(`Fix first: ${comp.errors[0].msg}`, 'error');
    return;
  }
  const game = new Game({ map: comp.map, spawn: comp.spawn, items: comp.items, pegs: comp.pegs, blades: comp.blades, slides: comp.slides, buttons: comp.buttons, links: comp.links, gravs: comp.gravs }, tables, { lives: 3 });
  if (fromHover && S.hover && inside(S.hover[0], S.hover[1])) {
    game.px = S.hover[0] * 4;
    game.py = S.hover[1] * 8;
    game.mode = MODE.PLAY;
    game.drawn = 16;
  }
  S.mode = 'play';
  S.play = { game, levelIndex: levelIndex(), acc: 0, last: performance.now(), tick: 0, overlay: null, fromHover, start: fromHover && S.hover ? [...S.hover] : null, level: Number((/\d+/.exec(S.name) || [1])[0]) };
  held.clear();
  document.body.classList.add('playing');
  $('play').textContent = 'Stop (Esc)';
  updateStatus();
  canvas.focus();
}

function stopPlay() {
  S.mode = 'edit';
  S.play = null;
  held.clear();
  document.body.classList.remove('playing');
  $('play').textContent = 'Play test (P)';
  updateStatus();
}

function stepPlay(now) {
  const p = S.play;
  const dt = Math.min(250, now - p.last);
  p.last = now;
  if (p.overlay) return;
  p.acc += dt;
  let n = 0;
  while (p.acc >= 20 && n < 6) {
    p.acc -= 20;
    n++;
    let bits = 0;
    for (const k of held) bits |= KEYS[k] || 0;
    p.game.step(bits);
    p.tick++;
    atlas.animateBelts(p.tick);
    for (const ev of p.game.events.splice(0)) {
      if (ev === 'cleared') p.overlay = { title: 'LEVEL CLEAR!', hint: 'Enter: play again    Esc: back to editing' };
      if (ev === 'gameover') p.overlay = { title: 'GAME OVER', hint: 'Enter: try again    Esc: back to editing' };
    }
    if (p.overlay) break;
  }
}

function drawPlay() {
  const p = S.play;
  const g = p.game;
  const cell = cellSize(S.zoom);
  atlas.levelIndex = p.levelIndex;
  ctx.setTransform(S.dpr, 0, 0, S.dpr, 0, 0);
  ctx.imageSmoothingEnabled = false;
  drawMap(ctx, atlas, g.map, cell, 1, tables.door ? { bytes: tables.door, fade: tables.fade, phase: g.doorPhase, steps: g.fadeSteps } : null);
  for (const peg of g.pegs) {
    const look = pegLook(peg.kind, peg.dir);
    drawSprite(ctx, look.shape, peg.x, peg.y, cell, look.colour, 8, 8);
  }
  if (g.mode !== MODE.OVER && g.py < 200) {
    let colour = COLORS.player;
    if (g.mode === MODE.SPAWN) colour = `hsl(${(g.mtimer * 22) % 360} 90% 60%)`;
    else if (g.mode === MODE.DYING) colour = g.mtimer & 2 ? '#e84a4a' : COLORS.player;
    drawPlayer(ctx, dissolveFrame(sprites[g.frame] || sprites[0], tables.dissolve, g.tpS4), g.px, g.py, cell, colour, g.drawn, COLORS.eye, bobFloat(p.tick)); // he bobs, 1 to 3 lines above his box
  }
  drawHud(ctx, cell, { score: g.score, level: p.level, lives: g.lives, left: g.left });
  if (g.mode === MODE.CLEAR) drawSuds(ctx, cell, g.mtimer);
  if (p.overlay) {
    ctx.fillStyle = 'rgba(0,0,0,0.6)';
    ctx.fillRect(0, (ROWS / 2 - 3) * cell, COLS * cell, 6 * cell);
    ctx.fillStyle = '#fff';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = `bold ${cell * 1.4}px ui-monospace, Menlo, monospace`;
    ctx.fillText(p.overlay.title, (COLS * cell) / 2, (ROWS / 2 - 0.8) * cell);
    ctx.font = `${cell * 0.6}px ui-monospace, Menlo, monospace`;
    ctx.fillText(p.overlay.hint, (COLS * cell) / 2, (ROWS / 2 + 1.4) * cell);
    ctx.textAlign = 'left';
  }
}

function frame(now) {
  requestAnimationFrame(frame);
  if (!ctx) return;
  if (S.mode === 'play') {
    stepPlay(now);
    drawPlay();
  } else {
    S.tick = Math.floor(now / 20);
    atlas.animateBelts(S.tick);
    drawEditor();
  }
}

// ------------------------------------------------------------------------------------------------
// buttons, keys, forms

function toast(msg, level = 'info') {
  const t = $('toast');
  t.textContent = msg;
  t.className = `show ${level}`;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (t.className = ''), level === 'error' ? 8000 : 4500);
}

function updateStatus() {
  const bar = $('status');
  if (S.mode === 'play') {
    bar.textContent = 'PLAYING   arrows / WASD move   Space / Z jump   R restart   Esc back to editing';
    return;
  }
  if (S.link) {
    bar.textContent = `LINKING button ${S.link.group + 1}: click a bomb block, vanishing block or sliding platform, or drag a box over blocks to make them fall (click again to unlink). Enter or Esc when done`;
    return;
  }
  const brush = S.tool === 'select' ? 'select' : S.brush ? S.brush.label || S.brush.name || S.brush.kind : '';
  let where = '';
  if (S.hover) {
    const [c, r] = S.hover;
    const ch = S.grid[r][c];
    const t = ch === '@' ? 'player start' : ch === 'p' ? 'peg' : ch === 'q' ? 'laser peg' : SLIDE_NAME[ch] ? `slide ${{ r: 'right', l: 'left', u: 'up', d: 'down' }[ch]}` : (tables.tiles.find((x) => x.char === ch) || {}).name || ch;
    where = `column ${c}, row ${r}: ${t}`;
    const span = bladeSpan(S.grid[r], c);
    if (span && span[1] - span[0] === BLADE_W - 1) {
      const mid = S.grid[r][span[0] + (BLADE_W >> 1)];
      const delay = mid === 'B' ? 'same as the first' : `${Number(mid) / 2}s after the first`;
      where += `    blades, delay ${delay}    [ ] to change`;
    }
  }
  bar.textContent = `${where}${where ? '    ' : ''}Tool: ${brush}`;
}

function updateButtons() {
  $('undo').disabled = !S.undo.length;
  $('redo').disabled = !S.redo.length;
  $('dirty').hidden = !isDirty();
  renderIssues();
}

function syncForm() {
  $('name').value = S.name;
  $('title').value = S.title;
  refreshLevelSelect();
  updateButtons();
}

function refreshLevelSelect() {
  const sel = $('level-select');
  sel.textContent = '';
  for (const lv of S.levels) {
    const o = document.createElement('option');
    o.value = lv.name;
    o.textContent = `${lv.index}. ${lv.name}${lv.title ? ` - ${lv.title}` : ''}`;
    sel.append(o);
  }
  if (!S.levels.some((l) => l.name === S.name)) {
    const o = document.createElement('option');
    o.value = S.name;
    o.textContent = `${S.name} (not saved yet)`;
    sel.append(o);
  }
  sel.value = S.name;
}

async function refreshLevels() {
  S.levels = await call('levels');
  refreshLevelSelect();
}

function confirmDiscard() {
  return !isDirty() || confirm('This level has changes that are not saved. Discard them?');
}

async function openLevel(name) {
  if (!confirmDiscard()) {
    $('level-select').value = S.name;
    return;
  }
  try {
    const res = await call(`level/${name}`);
    loadLevel(name, res.text);
  } catch (e) {
    toast(`Could not open ${name}: ${e.message}`, 'error');
  }
}

function nextName() {
  const nums = S.levels.map((l) => Number((/\d+$/.exec(l.name) || [0])[0]));
  return `level${Math.max(0, ...nums) + 1}`;
}

function newLevel() {
  if (!confirmDiscard()) return;
  const name = prompt('Name for the new level (lowercase letters, digits, _):', nextName());
  if (!name) return;
  if (!NAME_RE.test(name)) return toast('A level name is lowercase letters, digits and underscores, starting with a letter.', 'error');
  setGridFromRows(blankRows());
  S.name = name;
  S.title = '';
  S.loaded = null;
  S.undo = [];
  S.redo = [];
  S.sel = null;
  S.serverIssues = [];
  changed();
  syncForm();
}

function duplicateLevel() {
  const name = prompt('Name for the copy:', nextName());
  if (!name) return;
  if (!NAME_RE.test(name)) return toast('A level name is lowercase letters, digits and underscores, starting with a letter.', 'error');
  S.name = name;
  S.loaded = null;
  changed();
  syncForm();
  toast(`Editing a copy called ${name}. Save it to add it to the game.`);
}

async function save() {
  const errors = S.compiled.errors;
  if (errors.length) {
    toast(`Cannot save yet: ${errors[0].msg}`, 'error');
    return false;
  }
  S.name = $('name').value.trim();
  S.title = $('title').value.trim();
  if (!NAME_RE.test(S.name)) {
    toast('A level name is lowercase letters, digits and underscores, starting with a letter.', 'error');
    return false;
  }
  const exists = S.levels.some((l) => l.name === S.name);
  if (exists && S.loaded === null && !confirm(`${S.name} already exists in the game. Replace it?`)) return false;
  const body = serializeLevel(text(), S.name, S.title);
  try {
    const res = await call(`level/${S.name}`, 'PUT', { text: body });
    S.loaded = body;
    S.serverIssues = res.problems.map((m) => ({ msg: m, level: 'warn' }));
    localStorage.removeItem(DRAFT_KEY);
    await refreshLevels();
    syncForm();
    toast(`Saved ${res.path} as map ${res.index}. Run \`task build\` (or press "Run in emulator") to play it.`);
    return true;
  } catch (e) {
    toast(`Not saved: ${e.message}`, 'error');
    return false;
  }
}

async function runInEmulator() {
  if (isDirty() && !(await save())) return;
  try {
    const res = await call('run', 'POST', { name: S.name });
    toast(`Building and starting the game on map ${res.index}...`);
  } catch (e) {
    toast(e.message, 'error');
  }
}

function download() {
  const body = serializeLevel(text(), $('name').value.trim() || S.name, $('title').value.trim());
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([body], { type: 'text/plain' }));
  a.download = `${$('name').value.trim() || S.name}.txt`;
  a.click();
  URL.revokeObjectURL(a.href);
}

function importFile(file) {
  const reader = new FileReader();
  reader.onload = () => {
    if (!confirmDiscard()) return;
    const name = file.name.replace(/\.txt$/, '').toLowerCase().replace(/[^a-z0-9_]/g, '_').replace(/^[^a-z]+/, 'level_');
    loadLevel(name, String(reader.result), { onDisk: false });
    changed();
    toast(`Imported ${file.name}`);
  };
  reader.readAsText(file);
}

function wire() {
  $('level-select').addEventListener('change', (e) => openLevel(e.target.value));
  $('new').addEventListener('click', newLevel);
  $('duplicate').addEventListener('click', duplicateLevel);
  $('save').addEventListener('click', save);
  $('run').addEventListener('click', runInEmulator);
  $('download').addEventListener('click', download);
  $('import').addEventListener('change', (e) => e.target.files[0] && importFile(e.target.files[0]));
  $('undo').addEventListener('click', undo);
  $('redo').addEventListener('click', redo);
  $('play').addEventListener('click', () => (S.mode === 'play' ? stopPlay() : startPlay(false)));
  $('tool-brush').addEventListener('click', () => {
    S.tool = 'brush';
    updateTools();
  });
  $('tool-select').addEventListener('click', () => {
    S.tool = 'select';
    updateTools();
  });
  $('grid').addEventListener('change', (e) => (S.gridOn = e.target.checked));
  $('zoom').addEventListener('change', (e) => {
    S.zoom = Number(e.target.value);
    sizeCanvas();
  });
  $('name').addEventListener('input', () => {
    S.name = $('name').value.trim();
    saveDraft();
  });
  $('title').addEventListener('input', () => {
    S.title = $('title').value.trim();
    saveDraft();
    updateButtons();
  });
  window.addEventListener('beforeunload', (e) => {
    if (isDirty()) e.preventDefault();
  });
  window.addEventListener('keydown', onKey);
  window.addEventListener('keyup', (e) => held.delete(e.key));
  window.addEventListener('blur', () => held.clear());
}

function onKey(e) {
  const tag = (e.target.tagName || '').toLowerCase();
  const typing = tag === 'input' || tag === 'textarea' || tag === 'select';
  const mod = e.metaKey || e.ctrlKey;
  if (mod && e.key.toLowerCase() === 's') {
    e.preventDefault();
    if (S.mode === 'edit') save();
    return;
  }
  if (S.mode === 'play') {
    if (e.key === 'Escape') return stopPlay();
    if (KEYS[e.key] !== undefined) {
      e.preventDefault();
      held.add(e.key);
      return;
    }
    if (e.key === 'r' || e.key === 'R' || (e.key === 'Enter' && S.play.overlay)) {
      const from = S.play.fromHover ? S.play.start : null;
      if (from) S.hover = from;
      startPlay(!!from);
    }
    return;
  }
  if (typing) return;
  if (mod && e.key.toLowerCase() === 'z') {
    e.preventDefault();
    return e.shiftKey ? redo() : undo();
  }
  if (mod && e.key.toLowerCase() === 'y') {
    e.preventDefault();
    return redo();
  }
  if (mod && e.key.toLowerCase() === 'a') {
    e.preventDefault();
    S.tool = 'select';
    S.sel = { c0: 0, r0: 1, c1: COLS - 1, r1: ROWS - 1 };
    return updateTools();
  }
  if (mod && (e.key.toLowerCase() === 'c' || e.key.toLowerCase() === 'x')) {
    const st = selectionStamp(e.key.toLowerCase() === 'x');
    if (st) {
      e.preventDefault();
      addItem(st);
      selectBrush(st);
      S.sel = null;
      toast('Copied. Click the board to paste it.');
    }
    return;
  }
  if (e.key === 'Delete' || e.key === 'Backspace') {
    e.preventDefault();
    return clearSelection();
  }
  if (S.link && (e.key === 'Escape' || e.key === 'Enter')) {
    e.preventDefault();
    S.link = null;
    return updateStatus();
  }
  if (e.key === 'Escape') {
    S.sel = null;
    return;
  }
  if ((e.key === '[' || e.key === ']') && S.hover) {
    const before = snapshot();
    if (cycleBlade(S.hover[0], S.hover[1], e.key === ']' ? 1 : -1)) {
      e.preventDefault();
      pushUndo(before);
    }
    return;
  }
  const k = e.key.toLowerCase();
  if (k === 'p') return startPlay(e.shiftKey);
  if (k === 'b') {
    S.tool = 'brush';
    return updateTools();
  }
  if (k === 'v') {
    S.tool = 'select';
    return updateTools();
  }
  if (k === 'e') return selectBrush(ITEMS.find((i) => i.kind === 'erase'));
  if (k === 'g') {
    S.gridOn = !S.gridOn;
    $('grid').checked = S.gridOn;
  }
}

// ------------------------------------------------------------------------------------------------
// Mr. Bubble's frames: the sprite editor (sprites.html) may have saved new ones, so look again whenever this page is
// brought back to the front. The play test and the start marker then show them without a reload.

async function refreshSprites() {
  try {
    const res = await call('sprites');
    sprites = res.frames.map((f) => ({ rows: f.body, eyes: f.eyes, thirdPx: f.thirdPx }));
    applyPlayerColours((await call('palette')).palette); // he may have new colours too (the ice tiles take them on a reload)
  } catch {
    // keep the frames we have
  }
}

// ------------------------------------------------------------------------------------------------
// start up

async function boot() {
  let api;
  try {
    api = await call('tiles');
  } catch (e) {
    $('fatal').hidden = false;
    $('fatal').textContent = `Cannot reach the editor server (${e.message}). Start it with:  task editor`;
    return;
  }
  S.server = !staticCopy;
  tables = makeTables(api);
  atlas = new Atlas(api);
  sprites = api.sprites.map((s) => ({ rows: s.rows, eyes: s.eyes, thirdPx: s.thirdPx }));
  ctx = canvas.getContext('2d');
  try {
    S.levels = await call('levels');
  } catch {
    S.levels = [];
    S.server = false;
  }
  const avail = window.innerWidth - 520;
  S.zoom = Math.max(2, Math.min(4, Math.floor(avail / 320)));
  $('zoom').value = String(S.zoom);
  sizeCanvas();
  buildPalette();
  wire();
  window.addEventListener('focus', refreshSprites);
  document.addEventListener('visibilitychange', () => document.visibilityState === 'visible' && refreshSprites());
  S.name = nextName();
  setGridFromRows(blankRows());
  S.compiled = compileLevel(text(), tables);
  let draft = null;
  try {
    draft = JSON.parse(localStorage.getItem(DRAFT_KEY) || 'null');
  } catch {
    draft = null;
  }
  if (draft && draft.text) {
    loadLevel(draft.name, draft.text, { onDisk: false });
    S.loaded = draft.loaded;
    changed();
    toast('Restored your unsaved work from last time.');
  } else if (S.levels.length) {
    const last = S.levels[S.levels.length - 1];
    try {
      loadLevel(last.name, (await call(`level/${last.name}`)).text);
    } catch {
      changed(false);
    }
  } else changed(false);
  if (!S.server) toast('Published copy: you can look and play-test. Saving and the emulator need the local editor.');
  syncForm();
  window.editor = { S, tables, atlas, text, startPlay, stopPlay, save, loadLevel, undo, redo, selectBrush, ITEMS, held };
  requestAnimationFrame(frame);
}

boot();
