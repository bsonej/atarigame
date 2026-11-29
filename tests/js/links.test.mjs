// Buttons, the link layer, and falling parts.
import test from 'node:test';
import assert from 'node:assert/strict';
import { COLS, ROWS, compileLevel, parseLevelText, serializeLevel, LINK_ARM, LINK_SLIDE, LINK_FALL } from '../../web/model.mjs';
import { MODE, JOY } from '../../web/engine.js';
import { room, play, run, withLinks, tables } from './helpers.mjs';

const T = tables.T;
const cell = (g, c, r) => g.map[r * COLS + c];

test('the link layer compiles: buttons by run, bomb runs, a slide as a whole, a falling rectangle', () => {
  const rows = withLinks(
    room({ '23,10': '___', '15,20': 'XX', '16,20': 'v', '10,5': 'rrr', '8,30': 'WW', '9,30': 'WW' }),
    { '23,10': '222', '15,20': '11', '16,20': '1', '10,5': '2.2', '8,30': 'CC', '9,30': 'CC' },
  );
  const lv = compileLevel(rows, tables);
  assert.deepEqual(lv.errors, []);
  assert.deepEqual(lv.buttons, [[10, 23, 3, 1]], 'column, row, length, group (0-based)');
  assert.deepEqual(lv.links.filter((l) => l[0] === LINK_ARM), [[LINK_ARM, 0, 20, 15, 2], [LINK_ARM, 0, 20, 16, 1]], 'a run a row');
  assert.deepEqual(lv.links.filter((l) => l[0] === LINK_SLIDE), [[LINK_SLIDE, 1, 0, 0, 0]]);
  assert.deepEqual(lv.links.filter((l) => l[0] === LINK_FALL), [[LINK_FALL, 2, 0, 0, 0]]);
  assert.deepEqual(lv.gravs, [[30, 8, 2, 2]]);
  assert.equal(lv.slides[0].linked, 1);
});

test('a link layer survives text and back, and a level without one has none', () => {
  const rows = withLinks(room({ '23,10': '___', '15,20': 'XX' }), { '23,10': '111', '15,20': '11' });
  const text = serializeLevel(rows, 'level9', 'Test');
  assert.ok(text.includes('\nlinks:\n'));
  const back = parseLevelText(text);
  assert.deepEqual(back.errors, []);
  assert.deepEqual(back.rows, rows);
  assert.equal(compileLevel(room(), tables).buttons.length, 0);
  assert.ok(!serializeLevel(room(), 'level9', '').includes('links:'));
});

test('the link layer refuses what cannot work', () => {
  const bad = (map, links, what) => {
    const lv = compileLevel(withLinks(room(map), links), tables);
    assert.ok(lv.errors.some((e) => what.test(e.msg)), `${what}: ${lv.errors.map((e) => e.msg)}`);
  };
  bad({ '10,10': 'W' }, { '10,10': '1' }, /not on a button, a bomb block/);
  bad({ '10,10': 'WWW', '11,10': 'W' }, { '10,10': 'AAA', '11,10': 'A' }, /full rectangle/);
  bad({ '10,10': 'X' }, { '10,10': 'A' }, /cannot fall/);
  bad({ '10,10': 'WW' }, { '10,10': 'Ax' }, /unknown link character/);
  bad({ '10,10': 'rr', '10,12': 'W' }, { '10,10': '12' }, /more than one link number/);
  bad({ '5,3': '_', '5,5': '_', '5,7': '_', '5,9': '_', '5,11': '_', '5,13': '_', '5,15': '_', '5,17': '_', '5,19': '_' }, { '5,3': '1', '5,5': '1', '5,7': '1', '5,9': '1', '5,11': '1', '5,13': '1', '5,15': '1', '5,17': '1', '5,19': '1' }, /9 buttons/);
});

test('a button goes down when he stands on it, sets its bombs off once, and comes up when he steps off', () => {
  const g = play(withLinks(room({ '23,10': '___', '15,20': 'XXX' }), { '23,10': '111', '15,20': '111' }));
  const armed = () => g.tt.filter((s) => s.ph !== 0xff).length;
  assert.equal(armed(), 0);
  assert.equal(g.buttons.length, 1);
  assert.equal(cell(g, 10, 23), T.BUTTON);
  let presses = 0;
  for (let i = 0; i < 120 && !g.buttons[0].down; i++) g.step(JOY.RIGHT);
  assert.ok(g.buttons[0].down, 'down');
  assert.equal(cell(g, 11, 23), T.BUTTON_DOWN, 'every tile of the run shows it');
  assert.equal(armed(), 3, 'every tile of the bomb run has its fuse lit');
  g.events.length = 0;
  run(g, 30); // stands on it: nothing more happens
  assert.equal(g.events.filter((e) => e === 'button').length, 0);
  run(g, 60, JOY.RIGHT);
  assert.equal(g.buttons[0].down, 0, 'up again');
  assert.equal(cell(g, 11, 23), T.BUTTON);
  assert.equal(g.mode, MODE.PLAY);
});

test('standing on a button again sets everything off again', () => {
  const g = play(withLinks(room({ '23,10': '___', '10,40': '' }), { '23,10': '111' }));
  g.slides = [];
  let n = 0;
  g.fire = () => { n++; };
  for (let i = 0; i < 200 && n < 1; i++) g.step(JOY.RIGHT);
  for (let i = 0; i < 60; i++) g.step(JOY.RIGHT);
  for (let i = 0; i < 200 && n < 2; i++) g.step(JOY.LEFT);
  assert.equal(n, 2);
});

test('a linked sliding platform moves when the button goes down, and not when a jump crosses it', () => {
  const g = play(withLinks(room({ '23,10': '___', '14,30': 'rrrr' }), { '23,10': '111', '14,30': '1...' }));
  assert.equal(g.slides[0].linked, 1);
  run(g, 5);
  assert.equal(g.slides[0].on, 0);
  g.state = 1; g.jumped = 1; g.jt = 0xff; // a jump on the way down across it would have started a free slide
  g.slideX = 0;
  g.px = 31 * 4; g.py = 14 * 8 - 16 - 8;
  g.updateSlides();
  assert.equal(g.slides[0].on, 0, 'a jump does not move it');
  g.slides[0].on = 0;
  g.px = 8; g.py = 168; g.state = 0;
  for (let i = 0; i < 200 && !g.slides[0].on; i++) g.step(JOY.RIGHT);
  assert.equal(g.slides[0].on, 1);
  const c = g.slides[0].c;
  run(g, 3);
  assert.equal(g.slides[0].c, c + 3, 'a tile a frame to the right (the run stops at the wall)');
});

test('a released part falls a row a frame, as one piece, and stops on whatever is under it', () => {
  const g = play(withLinks(room({ '8,30': 'WW', '9,30': 'WW', '15,26': '########' }), { '8,30': 'AA', '9,30': 'AA' }));
  assert.equal(g.gravs.length, 1);
  run(g, 20);
  assert.equal(cell(g, 30, 8), T.WALL, 'nothing happens until a button releases it');
  g.gravs[0].on = 1;
  g.step(0);
  assert.equal(g.gravs[0].r, 9);
  assert.equal(cell(g, 30, 8), 0, 'the row it left is empty');
  assert.equal(cell(g, 31, 10), T.WALL);
  run(g, 10);
  assert.equal(g.gravs[0].r, 13, 'its two rows rest on the platform at row 15');
  assert.equal(g.gravs[0].on, 0);
  assert.equal(cell(g, 30, 13), T.WALL);
  assert.equal(cell(g, 31, 14), T.WALL);
  assert.equal(tables.canon[cell(g, 30, 15)], T.BRICK, 'the platform is untouched');
});

test('a falling part stops on the bottom row, and on an item', () => {
  const g = play(withLinks(room({ '20,30': 'W', '23,10': '' }), { '20,30': 'A' }));
  g.gravs[0].on = 1;
  run(g, 5);
  assert.equal(g.gravs[0].r, 22, 'the floor (row 23) holds it');
  const h = play(withLinks(room({ '5,30': 'W', '12,30': '*' }), { '5,30': 'A' }));
  h.gravs[0].on = 1;
  run(h, 20);
  assert.equal(h.gravs[0].r, 11, 'an item is something under it too');
  assert.equal(cell(h, 30, 12), T.ITEM);
});

test('a falling part that comes down on him kills him, and one that lands beside him does not', () => {
  const g = play(withLinks(room({ '5,8': 'WW' }), { '5,8': 'AA' }));
  g.px = 8 * 4; g.py = 21 * 8; g.state = 0;
  g.gravs[0].on = 1;
  run(g, 30);
  assert.equal(g.mode, MODE.DYING);
  const h = play(withLinks(room({ '5,20': 'WW' }), { '5,20': 'AA' }));
  h.gravs[0].on = 1;
  run(h, 30);
  assert.equal(h.mode, MODE.PLAY);
});

test('a part that falls onto a button keeps it down, and sets its group off', () => {
  const g = play(withLinks(
    room({ '23,10': '___', '8,30': 'WWW', '15,29': '_____', '14,36': 'XXX' }),
    { '23,10': '111', '8,30': 'AAA', '15,29': '22222', '14,36': '222' },
  ));
  assert.equal(g.buttons.length, 2);
  const shelf = g.buttons.find((b) => b.g === 1);
  const armed = () => g.tt.filter((s) => s.ph !== 0xff).length;
  for (let i = 0; i < 300 && !g.buttons[0].down; i++) g.step(JOY.RIGHT);
  run(g, 30);
  assert.equal(g.gravs[0].r, 14, 'it came down on the shelf (buttons are solid)');
  assert.equal(shelf.down, 1);
  assert.equal(cell(g, 31, 15), T.BUTTON_DOWN);
  assert.ok(armed() >= 1, 'and its bombs are lit');
  run(g, 120, JOY.RIGHT); // he walks off the first button: the held one stays down
  assert.equal(shelf.down, 1);
});

test('nothing changes for a level without a link layer', () => {
  const g = play(room());
  assert.equal(g.buttons.length + g.links.length + g.gravs.length, 0);
  run(g, 10);
  assert.equal(g.mode, MODE.PLAY);
});
