// web/model.mjs and web/palette.js. Run with: node --test tests/js
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import path from 'node:path';
import { applyCaps, applyTwins, parseLevelText, compileLevel, serializeLevel, titleOf, blankRows, COLS, ROWS, bladeRuns, bladeDelays, slideRuns, levelMeta, defaultNumber, compareLevels, levelSize, cartPack, cartStatus } from '../../web/model.mjs';
import { execFileSync } from 'node:child_process';
import { GROUPS, STAMPS, offeredTiles, trampolineSpan, absorbTrampolines, isTrampolinePiece, bladeSpan, isBladePiece, packAround, makeRoom } from '../../web/palette.js';
import { Atlas, chuteFrame } from '../../web/render.js';
import { api, tables, ROOT, room } from './helpers.mjs';

const T = tables.T;

test('every tile with a map character can be placed from the palette (except the empty tile)', () => {
  const offered = offeredTiles();
  const missing = api.tiles.filter((t) => t.char && !t.family && t.name !== 'EMPTY' && !offered.has(t.name)).map((t) => t.name);
  assert.deepEqual(missing, []);
});

test('the palette only names tiles that exist, and every stamp fits on the board', () => {
  const names = new Set(api.tiles.map((t) => t.name));
  for (const n of offeredTiles()) assert.ok(n === 'PEG' || n === 'LPEG' || names.has(n), n);
  for (const s of STAMPS) {
    const w = Math.max(...s.cells.map((c) => c[0])) + 1;
    const h = Math.max(...s.cells.map((c) => c[1])) + 1;
    assert.ok(w <= COLS && h <= ROWS - 1, s.label);
  }
  assert.ok(GROUPS.length >= 5);
});

test('end caps appear where a platform meets something else', () => {
  const map = applyCaps([...Array(40).fill(0)].map((_, i) => (i >= 3 && i <= 6 ? T.BRICK : i === 9 ? T.BRICK : 0)), tables.caps);
  const caps = tables.caps[T.BRICK];
  assert.equal(map[3], caps.L);
  assert.equal(map[4], T.BRICK);
  assert.equal(map[6], caps.R);
  assert.equal(map[9], caps.LR);
});

test('a block touching the screen edge keeps a plain edge', () => {
  const row = Array(40).fill(0);
  row[0] = row[1] = T.BRICK;
  const out = applyCaps(row, tables.caps);
  assert.equal(out[0], T.BRICK);
  assert.equal(out[1], tables.caps[T.BRICK].R);
});

test('caps never change what the game thinks a tile is', () => {
  for (const [fam, v] of Object.entries(tables.caps)) for (const b of Object.values(v)) assert.equal(tables.canon[b], Number(fam));
});

test('compiling reports problems without throwing', () => {
  const rows = room();
  rows[5] = rows[5].replace('.', '?');
  const c = compileLevel(rows, tables);
  assert.ok(c.errors.some((e) => /unknown character '\?' at row 5/.test(e.msg)));
  const none = compileLevel(room().map((r) => r.replace('@', '.')), tables);
  assert.ok(none.errors.some((e) => /no '@'/.test(e.msg)));
  const two = room();
  two[3] = '#' + '@' + two[3].slice(2);
  assert.ok(compileLevel(two, tables).errors.some((e) => /more than one/.test(e.msg)));
  const noItems = compileLevel(room().map((r) => r.replace('*', '.')), tables);
  assert.ok(noItems.errors.some((e) => /no items/.test(e.msg)));
});

test('a peg sweeps the whole platform: tiles of every kind count, only a solid in its own row ends it', () => {
  // brick, belts, a spike, a step, ice, a one-way platform, a ladder, a chute, then brick again: one platform
  const run = room({ '10,5': 'p', '11,4': '#>(^S~=H\\#' });
  const ok = compileLevel(run, tables);
  assert.deepEqual(ok.errors, []);
  assert.deepEqual(ok.pegs, [[16, 80, 16, 52, 1, 0]], 'columns 4-13');
  // the same, with the marker nearer the right end: it starts there going left
  assert.deepEqual(compileLevel(room({ '10,12': 'p', '11,4': '#>(^S~=H\\#' }), tables).pegs, [[52, 80, 16, 52, 255, 0]]);
  // a solid in the peg's own row (a wall) ends the run; items, doors and gaps end it too
  assert.deepEqual(compileLevel(room({ '10,5': 'p', '10,9': 'W', '11,4': '#>(^S~=H\\#' }), tables).pegs, [[16, 80, 16, 32, 1, 0]]);
  assert.deepEqual(compileLevel(room({ '10,5': 'p', '11,4': '##*#####' }), tables).pegs, [[20, 80, 16, 20, 255, 0]]);
  // things standing on the platform that are not solid (a step, a spike, a ladder) do not end it
  assert.deepEqual(compileLevel(room({ '10,5': 'p', '10,7': 'S^H', '11,4': '########' }), tables).pegs, [[16, 80, 16, 44, 1, 0]]);
});

test('a peg needs a block under it that is at least two wide', () => {
  assert.ok(compileLevel(room({ '10,5': 'p' }), tables).errors.some((e) => /needs a platform tile/.test(e.msg)));
  assert.ok(compileLevel(room({ '10,5': 'p', '11,5': '#' }), tables).errors.some((e) => /only one tile wide/.test(e.msg)));
  const ok = compileLevel(room({ '10,5': 'p', '11,4': '######' }), tables);
  assert.deepEqual(ok.errors, []);
  assert.deepEqual(ok.pegs, [[16, 80, 16, 36, 1, 0]]);
});

test('a laser peg is the same patrol with a kind byte', () => {
  const g = compileLevel(room({ '10,5': 'q', '11,4': '######' }), tables);
  assert.deepEqual(g.errors, []);
  assert.deepEqual(g.pegs, [[16, 80, 16, 36, 1, 1]]);
});

test('a level file survives parse and serialise', () => {
  const rows = room({ '10,5': '=====' });
  const text = serializeLevel(rows, 'level7', 'Test Title');
  const parsed = parseLevelText(text);
  assert.deepEqual(parsed.errors, []);
  assert.deepEqual(parsed.rows, rows);
  assert.equal(titleOf(parsed.header), 'Test Title');
  assert.equal(titleOf(parseLevelText(serializeLevel(rows, 'level7', '')).header), '');
});

test('every shipped level parses and compiles cleanly', () => {
  const dir = path.join(ROOT, 'assets/levels');
  for (const f of readdirSync(dir).filter((n) => n.endsWith('.txt'))) {
    const parsed = parseLevelText(readFileSync(path.join(dir, f), 'utf8'));
    assert.deepEqual(parsed.errors, [], f);
    const c = compileLevel(parsed.rows, tables);
    assert.deepEqual(c.errors, [], f);
  }
});

test('the new-level template is a valid level', () => {
  const c = compileLevel(blankRows().map((r) => r), tables);
  // it has a start but no items yet: that is the one thing a new level still needs
  assert.deepEqual(c.errors.map((e) => e.msg), ["no items ('*') to collect"]);
  assert.ok(c.spawn);
});


test('dots go in every second middle tile of a run, never on an end cap, and are counted with the items', () => {
  const T = tables.T;
  const c = compileLevel(room({ '10,3': '###########' }), tables); // a run of 11 in columns 3-13
  assert.deepEqual([4, 5, 6, 7, 8, 9, 10, 11, 12].map((col) => c.map[10 * 40 + col] === T.BRICK_DOT), [true, false, true, false, true, false, true, false, true]);
  assert.equal(c.map[10 * 40 + 3], tables.caps[T.BRICK].L);
  assert.equal(c.map[10 * 40 + 13], tables.caps[T.BRICK].R);
  assert.equal(c.dots, 5);
  assert.equal(c.items, c.stars + c.dots, 'everything to collect is one number');
});

test('a platform with only ends has no dot, and a tile without headroom gets none', () => {
  const T = tables.T;
  const c = compileLevel(room({ '10,3': '##', '14,3': '#######', '13,6': 'W' }), tables);
  assert.ok(![3, 4].some((col) => c.map[10 * 40 + col] === T.BRICK_DOT));
  // the platform in columns 3-9 of row 14 would have dots at 4, 6, 8; the wall tile above column 6 blocks that one
  assert.deepEqual([4, 6, 8].map((col) => c.map[14 * 40 + col] === T.BRICK_DOT), [true, false, true]);
});

test('no dot goes where the player would have to stand in spikes to eat it', () => {
  const T = tables.T;
  const c = compileLevel(room({ '14,3': '#######', '13,6': '^' }), tables);
  assert.deepEqual([4, 6, 8].map((col) => c.map[14 * 40 + col] === T.BRICK_DOT), [true, false, true]);
});

test('every level needs an exit door with room above it and beside it', () => {
  const noDoor = room().map((r) => r.replace('D', '.'));
  assert.ok(compileLevel(noDoor, tables).errors.some((e) => e.msg.includes('no exit door')));
  for (const [key, ch] of [['21,37', 'W'], ['20,38', '*'], ['22,38', 'W']]) {
    const blocked = room({ [key]: ch });
    assert.ok(compileLevel(blocked, tables).errors.some((e) => e.msg.includes('needs an empty space')), key);
  }
  const ok = compileLevel(room(), tables);
  assert.deepEqual(ok.errors, []);
  assert.deepEqual(ok.doors, [[37, 22]]);
});

test('the palette from the server drives the row colours (assets/palette.txt)', () => {
  assert.equal(tables.palette.hues.length, 8);
  for (const k of ['grey', 'white', 'ice', 'hud', 'background']) assert.equal(typeof tables.palette[k], 'number', k);
});

// ---- the chutes' screw thread -----------------------------------------------------------------------------------

const thread = (name) => [...tables.byByte[T[name]].rows, ...tables.byByte[T[`${name}_B`]].rows];
const asRows = (frame) => [...frame[0], ...frame[1]];

test('a chute and its twin: the twin goes on odd rows only and the game sees a plain chute', () => {
  assert.equal(tables.twins[T.SLIDE_R], T.SLIDE_R_B);
  assert.equal(tables.twins[T.SLIDE_L], T.SLIDE_L_B);
  for (const [plain, twin] of Object.entries(tables.twins)) assert.equal(tables.canon[twin], Number(plain));
  const data = Array(COLS * ROWS).fill(0);
  for (let r = 4; r < 12; r++) data[r * COLS + 7] = T.SLIDE_R;
  data[5 * COLS + 8] = T.BRICK;
  const out = applyTwins(data, tables.twins);
  assert.deepEqual([4, 5, 6, 7, 8, 9, 10, 11].map((r) => out[r * COLS + 7]), [T.SLIDE_R, T.SLIDE_R_B, T.SLIDE_R, T.SLIDE_R_B, T.SLIDE_R, T.SLIDE_R_B, T.SLIDE_R, T.SLIDE_R_B]);
  assert.equal(out[5 * COLS + 8], T.BRICK);
  assert.equal(data[5 * COLS + 7], T.SLIDE_R, 'the input is left alone');
});

test('a level compiles with the twins in: stacks alternate', () => {
  const rows = room({ '10,10': '\\', '11,11': '\\', '12,12': '\\', '13,13': '\\', '14,25': '/', '15,25': '/', '16,25': '/' });
  const c = compileLevel(rows, tables);
  const at = (r, col) => c.map[r * COLS + col];
  assert.deepEqual([at(10, 10), at(11, 11), at(12, 12), at(13, 13)], [T.SLIDE_R, T.SLIDE_R_B, T.SLIDE_R, T.SLIDE_R_B]);
  assert.deepEqual([at(14, 25), at(15, 25), at(16, 25)], [T.SLIDE_L, T.SLIDE_L_B, T.SLIDE_L]);
});

test('the thread of each chute lines up from tile to tile, and the left one is the right one mirrored', () => {
  const R = thread('SLIDE_R').map((r) => [...r].map(Number));
  const L = thread('SLIDE_L').map((r) => [...r].map(Number));
  for (let y = 0; y < 16; y++) {
    assert.deepEqual(L[y], [...R[y]].reverse());
    for (let x = 0; x < 3; x++) {
      assert.equal(R[(y + 4) % 16][x], R[y][x + 1], `right, row ${y}`);
      assert.equal(L[(y + 4) % 16][x + 1], L[y][x], `left, row ${y}`);
    }
  }
});

test('chuteFrame: the down thread moves a row down every second frame and comes round in 32 frames; the up one goes up', () => {
  const h = thread('SLIDE_R');
  for (let t = 0; t < 64; t += 2) {
    const now = asRows(chuteFrame(h, t));
    assert.deepEqual(asRows(chuteFrame(h, t + 1)), now, 'odd frames change nothing');
    assert.deepEqual(asRows(chuteFrame(h, t + 2)).slice(1), now.slice(0, -1), 'everything moves down by one row');
    assert.deepEqual(asRows(chuteFrame(h, t + 32)), now);
    assert.deepEqual(asRows(chuteFrame(h, t + 2, true)).slice(0, -1), asRows(chuteFrame(h, t, true)).slice(1), 'the up chute: everything moves up by one row');
    assert.deepEqual(asRows(chuteFrame(h, t + 32, true)), asRows(chuteFrame(h, t, true)));
  }
});

test('the editor draws the thread the way the game does (same rows at the same frame), and nothing else moves', () => {
  const saved = globalThis.document;
  globalThis.document = { createElement: () => ({ getContext: () => ({ set fillStyle(v) {}, fillRect() {} }), width: 0, height: 0 }) };
  try {
    const atlas = new Atlas(api);
    const brick = atlas.rows[T.BRICK];
    for (const tick of [0, 1, 2, 7, 30, 31, 46, 63, 64]) {
      atlas.animateBelts(tick);
      for (const name of ['SLIDE_R', 'SLIDE_L']) {
        const want = chuteFrame(thread(name), tick, name === 'SLIDE_L');
        assert.deepEqual(atlas.rows[T[name]], want[0], `${name} at ${tick}`);
        assert.deepEqual(atlas.rows[T[`${name}_B`]], want[1], `${name}_B at ${tick}`);
      }
      assert.equal(atlas.rows[T.BRICK], brick);
    }
  } finally {
    globalThis.document = saved;
  }
});

test('a trampoline run is one piece: the span, a partial selection, and the 6-tile stamp', () => {
  const row = '.TTTTTT.'.split('');
  assert.deepEqual(trampolineSpan(row, 3), [1, 6]);
  assert.equal(trampolineSpan(row, 0), null);
  const grid = [row];
  assert.deepEqual(absorbTrampolines(grid, { c0: 4, r0: 0, c1: 4, r1: 0 }), { c0: 1, r0: 0, c1: 6, r1: 0 });
  assert.equal(isTrampolinePiece(STAMPS.find((s) => s.label === 'Trampoline').cells), true);
  assert.equal(isTrampolinePiece([[0, 0, 'TRAMPOLINE'], [1, 0, 'TRAMPOLINE']]), false);
  assert.equal(GROUPS.some((g) => g.items.some((i) => i.name === 'TRAMPOLINE')), false);
  assert.deepEqual(STAMPS.find((s) => s.label === 'Trampoline').cells.map((c) => c[2]), Array(6).fill('TRAMPOLINE'));
  assert.ok(offeredTiles().has('TRAMPOLINE'), 'the stamp is how it is placed');
});

test('a blade hazard is one piece of 7, and a middle digit is its delay after the first', () => {
  const row = '.BBBBBBB.BBB2BBB.';
  assert.deepEqual(bladeSpan(row, 3), [1, 7]);
  assert.equal(isBladePiece(STAMPS.find((s) => s.label === 'Blades').cells), true);
  assert.equal(GROUPS.some((g) => g.items.some((i) => i.name === 'BLADE')), false);
  const grid = ['.'.repeat(40), 'BBBBBBB' + '.'.repeat(20) + 'BBB3BBB' + '.'.repeat(6), 'BBB2BBB' + '.'.repeat(33)];
  const { runs, problems } = bladeRuns(grid);
  assert.deepEqual(problems, []);
  assert.deepEqual(runs, [
    { c: 0, r: 1, off: null },
    { c: 27, r: 1, off: 3 },
    { c: 0, r: 2, off: 2 },
  ]);
  assert.deepEqual(bladeDelays(runs).map((b) => b.off), [0, 3, 2]);
  assert.deepEqual(bladeDelays([{ c: 0, r: 1, off: 2 }, { c: 0, r: 2, off: null }]).map((b) => b.off), [2, 2]);
  assert.equal(bladeRuns(['.', 'BBB']).problems[0].msg.includes('always 7'), true);
  assert.equal(bladeRuns(['BBBBB' + '.'.repeat(35)]).problems.length, 1, 'the old width is refused');
  assert.equal(bladeRuns(['B2BBBBB' + '.'.repeat(33)]).problems.length, 1, 'the digit goes in the middle');
});

test('moving a palette tile pushes neighbours aside instead of reflowing into rows', () => {
  const left = { x: 0, y: 0, w: 40, h: 40 };
  const right = { x: 100, y: 4, w: 40, h: 40 };
  const below = { x: 8, y: 120, w: 40, h: 40 };
  const moved = { x: 20, y: 8, w: 40, h: 40 };
  const height = makeRoom(400, [left, right, below, moved], moved, 8, false);
  const gap = (a, b) => {
    const dx = Math.abs((a.x + a.w / 2) - (b.x + b.w / 2));
    const dy = Math.abs((a.y + a.h / 2) - (b.y + b.h / 2));
    const overlapX = (a.w + b.w) / 2 + 8 - dx;
    const overlapY = (a.h + b.h) / 2 + 8 - dy;
    return overlapX > 0.5 && overlapY > 0.5;
  };
  assert.equal(gap(moved, left), false);
  assert.equal(gap(moved, right), false);
  assert.equal(gap(below, moved), false);
  assert.ok(Math.abs(below.x - 8) < 1 && Math.abs(below.y - 120) < 1, 'a tile out of the way stays put');
  assert.ok(Math.abs(right.y - 4) < 30, 'the tile beside it is not packed onto a new row');
  assert.ok(moved.x !== 0 || moved.y !== 0);
  assert.ok(height >= moved.y + moved.h);
});

test('a palette tile stays where it is put and the others pack around that spot', () => {
  const row = [{ w: 40, h: 20 }, { w: 40, h: 20 }, { w: 40, h: 20 }];
  packAround(200, row, null, 6);
  assert.deepEqual(row.map((t) => [t.x, t.y]), [[0, 0], [46, 0], [92, 0]]);
  const tiles = [{ w: 50, h: 40 }, { w: 50, h: 40 }];
  const pin = { w: 50, h: 40, x: 20, y: 8 };
  const height = packAround(200, [...tiles, pin], pin, 6);
  assert.deepEqual([pin.x, pin.y], [20, 8]);
  for (const tile of tiles) {
    const hit = tile.x < pin.x + pin.w + 6 && tile.x + tile.w + 6 > pin.x && tile.y < pin.y + pin.h + 6 && tile.y + tile.h + 6 > pin.y;
    assert.equal(hit, false);
  }
  assert.ok(height >= pin.y + pin.h);
  assert.ok(tiles.some((tile) => tile.x !== 0 || tile.y !== 0));
});

test('the palette offers the chutes and the ready-made runs, and not the twins', () => {
  const offered = offeredTiles();
  assert.ok(offered.has('SLIDE_R') && offered.has('SLIDE_L'));
  assert.ok(!offered.has('SLIDE_R_B') && !offered.has('SLIDE_L_B'));
  for (const label of ['Chute down', 'Chute up']) assert.ok(STAMPS.some((s) => s.label === label), label);
});

// ---- teleporters ---------------------------------------------------------------------------------------------------
test('the palette offers the two teleports in their own group, with a tooltip and a short stamp each', () => {
  const group = GROUPS.find((g) => g.title === 'Teleports');
  assert.ok(group);
  assert.deepEqual(group.items.map((i) => i.name), ['TELEPORT', 'TELEPORT_ONCE']);
  assert.ok(group.items.every((i) => i.tip.length > 40));
  assert.deepEqual(STAMPS.filter((s) => /teleport/i.test(s.label)).map((s) => s.cells.length), [3, 3]);
  assert.deepEqual([T.TELEPORT, T.TELEPORT_ONCE], [125, 126]);
});

const errorsOf = (edit) => compileLevel(room(edit), tables).errors.map((e) => e.msg);

test('the checks: two teleporters are fine, one is an error, a group of both kinds is an error', () => {
  assert.deepEqual(errorsOf({ '22,6': 'ZZZ', '15,30': 'zz' }), []);
  assert.deepEqual(errorsOf({}), [], 'no teleporters, no rule');
  assert.ok(errorsOf({ '22,6': 'ZZZ' }).some((m) => /only one/.test(m)));
  assert.ok(errorsOf({ '22,6': 'ZZ', '21,7': 'Z', '15,30': 'ZZ' }).length === 0, 'tiles that touch of one kind are one teleporter');
  const mixed = errorsOf({ '22,6': 'ZZz', '15,30': 'ZZ' });
  assert.ok(mixed.some((m) => /mixes the two kinds/.test(m) && /column 6, row 22/.test(m)), mixed.join('; '));
  assert.ok(errorsOf({ '22,6': 'Z', '23,6': 'z', '15,30': 'ZZ' }).some((m) => /mixes/.test(m)), 'above and below touch too');
  assert.deepEqual(errorsOf({ '22,6': 'ZZ.zz', '15,30': 'ZZ' }), [], 'a gap keeps them apart');
});

test('the checks: the first tile needs room to stand on and a group is at most 64 tiles', () => {
  const low = errorsOf({ '22,6': 'ZZZ', '15,30': 'ZZ', '20,6': '#' });
  assert.ok(low.some((m) => /no room to stand/.test(m)), low.join('; '));
  assert.ok(errorsOf({ '22,6': 'ZZZ', '15,30': 'ZZ', '14,30': '^' }).some((m) => /no room to stand/.test(m)), 'a spike over the first tile is no room either');
  assert.ok(errorsOf({ '22,6': 'ZZZ', '2,30': 'ZZ' }).some((m) => /no room to stand/.test(m)), 'first tile on row 2: no room under the score row');
  const wall = {};
  for (let r = 5; r < 14; r++) wall[`${r},3`] = 'ZZZZZZZZ';
  assert.ok(errorsOf({ ...wall, '22,16': 'ZZ' }).some((m) => /72 tiles/.test(m)));
});

test('the editor reads the groups the way the asset tool does', () => {
  const rows = room({ '22,6': 'ZZ', '21,7': 'Z', '15,30': 'ZZ' });
  const c = compileLevel(rows, tables);
  assert.equal(c.map[22 * 40 + 6], T.TELEPORT);
  assert.equal(c.map[21 * 40 + 7], T.TELEPORT);
  assert.equal(c.dots, 0, 'no dots on teleporters');
});

test('both teleport tiles are drawn, glowing too', () => {
  const t = api.tiles.filter((x) => x.name.startsWith('TELEPORT'));
  assert.equal(t.length, 2);
  assert.ok(t.every((x) => x.glow && x.solid));
  assert.notDeepEqual(t[0].rows, t[1].rows);
  assert.equal(tables.canon[T.TELEPORT | 0x80], T.TELEPORT);
});

test('a line of the same sliding platform is one run, and the map shows ordinary brick', () => {
  const rows = room({ '10,4': 'rrrr', '8,20': 'u', '9,20': 'u', '10,20': 'u' });
  const found = slideRuns(rows);
  assert.deepEqual(found.problems, []);
  assert.deepEqual(found.runs, [
    { c: 4, r: 10, len: 4, dir: 0, horiz: 1 },
    { c: 20, r: 8, len: 3, dir: 3, horiz: 0 },
  ]);
  const compiled = compileLevel(rows, tables);
  assert.deepEqual(compiled.errors, []);
  assert.equal(tables.canon[compiled.map[10 * 40 + 4]], T.BRICK);
  assert.equal(tables.canon[compiled.map[8 * 40 + 20]], T.BRICK);
  assert.notEqual(compiled.map[10 * 40 + 4], T.WALL);
});

// ---- level numbers and the cartridge flag ----

test('a level header can carry its number and its cartridge flag, and they survive a save', () => {
  const rows = blankRows();
  const text = serializeLevel(rows, 'level4', 'Assembly Line', { number: 2.5, cart: true });
  assert.match(text, /^# Level 4: Assembly Line\. .*\n#! number: 2\.5\n#! cart: yes\n# Characters/);
  const parsed = parseLevelText(text);
  assert.deepEqual(parsed.rows, rows);
  assert.equal(titleOf(parsed.header), 'Assembly Line');
  assert.deepEqual(levelMeta(parsed.header, 'level4'), { number: 2.5, cart: true, numbered: true, errors: [] });
  assert.match(serializeLevel(rows, 'level4', '', { number: 7, cart: false }), /#! number: 7\n#! cart: no\n/);
  assert.doesNotMatch(serializeLevel(rows, 'level4', ''), /#!/, 'without meta the header is as it was');
});

test('a level without a number takes the last number in its name, and one without a flag is left out of the cartridge', () => {
  assert.deepEqual(levelMeta([], 'level12'), { number: 12, cart: false, numbered: false, errors: [] });
  assert.equal(defaultNumber('boss'), 999);
  assert.equal(defaultNumber('level2_v3'), 3);
  assert.equal(defaultNumber('level1234'), 999);
});

test('a bad number or flag is reported, not guessed at', () => {
  for (const line of ['#! number: abc', '#! number: 1000', '#! number: 1.234', '#! number: -2', '#! number:', '#! cart: maybe']) {
    assert.equal(levelMeta([line], 'level1').errors.length, 1, line);
  }
  assert.equal(levelMeta(['#! number: 1', '#! number: 2'], 'level1').errors.length, 1);
  for (const v of ['yes', 'YES', 'true', '1']) assert.equal(levelMeta([`#! cart: ${v}`], 'level1').cart, true, v);
  for (const v of ['no', 'No', 'false', '0']) assert.equal(levelMeta([`#! cart: ${v}`], 'level1').cart, false, v);
});

test('levels are ordered by number, then by name', () => {
  const list = [
    { name: 'level10', number: 10 }, { name: 'level2', number: 3 }, { name: 'b', number: 3 }, { name: 'a', number: 2.5 }, { name: 'level1', number: 1 },
  ];
  assert.deepEqual(list.sort(compareLevels).map((l) => l.name), ['level1', 'a', 'b', 'level2', 'level10']);
});

test('the size of a level is what the asset tool says', () => {
  const sizes = JSON.parse(execFileSync('python3', ['-c', `
import json, sys
sys.path.insert(0, 'tools')
import build_assets as ba
from pathlib import Path
levels = ba.load_levels(Path('assets'), ba.parse_tiles(Path('assets/tiles.txt')))
print(json.dumps({lv['name']: [lv['number'], lv['cart'], ba.level_size(lv)] for lv in levels}))`], { cwd: ROOT, encoding: 'utf8' }));
  assert.ok(Object.keys(sizes).length >= 6);
  for (const [name, [number, cart, size]] of Object.entries(sizes)) {
    const text = readFileSync(path.join(ROOT, 'assets/levels', `${name}.txt`), 'utf8');
    const parsed = parseLevelText(text);
    const meta = levelMeta(parsed.header, name);
    assert.equal(meta.number, number, `${name}: number`);
    assert.equal(meta.cart, cart, `${name}: cart`);
    assert.equal(levelSize(compileLevel(parsed.rows, tables)), size, `${name}: size`);
  }
});

test('the cartridge packs levels the way the asset tool does and says when they do not fit', () => {
  const limits = { bankSize: 8192, banks: 10, maxLevels: 133 };
  assert.deepEqual(cartPack([5000, 4000, 3000, 8100, 100], limits).banks, [0, 1, 1, 2, 3]);
  assert.equal(cartPack(Array(11).fill(8192), limits).ok, false);
  assert.equal(cartPack([8193], limits).ok, false);
  assert.equal(cartPack(Array(133).fill(10), limits).ok, true);
  assert.equal(cartPack(Array(134).fill(10), limits).ok, false);
  const levels = [{ name: 'a', number: 1, cart: true, size: 3000 }, { name: 'b', number: 2, cart: false, size: 9000 }, { name: 'c', number: 3, cart: true, size: 6000 }];
  const status = cartStatus(levels, limits);
  assert.deepEqual([status.count, status.bytes, status.ok, status.bank, status.capacity], [2, 9000, true, 2, 81920]);
  assert.equal(cartStatus([{ name: 'a', number: 1, cart: true, size: 9000 }], limits).ok, false);
  assert.equal(cartStatus([{ name: 'a', number: 1, cart: true, size: NaN }], limits).count, 0, 'a level that does not compile is not counted');
});
