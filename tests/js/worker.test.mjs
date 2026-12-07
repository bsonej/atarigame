// worker/src/api.mjs: the hosted editor's API, run against an in-memory SQLite that stands in for D1 and the site's files for the assets.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import path from 'node:path';
import { handle, MAX_FAILS, MAX_USER_LEVELS } from '../../worker/src/api.mjs';
import { ROOT } from './helpers.mjs';

const MIGRATION = readFileSync(path.join(ROOT, 'worker/migrations/0001_levels.sql'), 'utf8');
const LEVEL1 = readFileSync(path.join(ROOT, 'assets/levels/level1.txt'), 'utf8');
const BASE = 'https://levels.example';

/** D1's interface (prepare / bind / all / first / run) over node's sqlite. */
function d1(db) {
  const wrap = (st, args) => ({
    all: async () => ({ results: st.all(...args) }),
    first: async () => st.get(...args) ?? null,
    run: async () => ({ meta: { changes: Number(st.run(...args).changes) } }),
  });
  return { prepare: (sql) => ({ ...wrap(db.prepare(sql), []), bind: (...args) => wrap(db.prepare(sql), args) }) };
}

/** The site's files: web/ */
const ASSETS = {
  async fetch(request) {
    const file = path.join(ROOT, 'web', new URL(request.url).pathname);
    if (!existsSync(file)) return new Response('not found', { status: 404 });
    return new Response(readFileSync(file), { headers: { 'Content-Type': 'application/json' } });
  },
};

function setup(extra = {}) {
  const db = new DatabaseSync(':memory:');
  db.exec(MIGRATION);
  const env = { DB: d1(db), ASSETS, ADMIN_PASSPHRASE: 'open sesame', ...extra };
  const call = async (method, route, body, headers = {}) => {
    const res = await handle(new Request(`${BASE}/api/${route}`, {
      method,
      headers: { 'X-Editor': '1', ...headers },
      body: body === undefined ? undefined : JSON.stringify(body),
    }), env);
    return { status: res.status, body: await res.json() };
  };
  const admin = (pass = 'open sesame') => ({ Authorization: `Bearer ${pass}` });
  return { db, env, call, admin };
}

/** level1's map as a new level: the number and the cart flag changed. */
function level(name, number, { cart = false, title = 'Mine' } = {}) {
  const lines = LEVEL1.split('\n').filter((l) => !l.startsWith('#!'));
  lines[0] = `# Level ${name.replace(/\D+/g, '') || 0}: ${title}. 40 columns x 24 rows. Row 0 is reserved for the score display.`;
  lines.splice(1, 0, `#! number: ${number}`, `#! cart: ${cart ? 'yes' : 'no'}`);
  return lines.join('\n');
}

test('the levels that ship with the game are listed, locked, in play order', async () => {
  const { call } = setup();
  const { status, body } = await call('GET', 'levels');
  assert.equal(status, 200);
  assert.deepEqual(body.map((l) => l.name), ['level1', 'level2', 'level3', 'level4', 'level5', 'level6']);
  assert.ok(body.every((l) => l.locked && l.builtin));
  assert.deepEqual(body.map((l) => l.index), [1, 2, 3, 4, 5, 6]);
  assert.equal(body[0].title, 'A little of everything');
});

test('the editor data is served and says the editor is hosted', async () => {
  const { call } = setup();
  assert.equal((await call('GET', 'tiles')).body.hosted, true);
  for (const name of ['sprites', 'palette', 'disk']) assert.equal((await call('GET', name)).status, 200, name);
  assert.equal((await call('GET', 'level/level2')).body.text.split('\n')[0].startsWith('# Level 2'), true);
});

test('anyone can make a level, and everyone sees it', async () => {
  const { call } = setup();
  const saved = await call('PUT', 'level/mine', { text: level('mine', 7.5) });
  assert.equal(saved.status, 200, JSON.stringify(saved.body));
  assert.deepEqual([saved.body.ok, saved.body.index, saved.body.problems], [true, 7, []]);
  const list = (await call('GET', 'levels')).body;
  assert.deepEqual(list.map((l) => l.name), ['level1', 'level2', 'level3', 'level4', 'level5', 'level6', 'mine']);
  const mine = list.find((l) => l.name === 'mine');
  assert.deepEqual([mine.title, mine.number, mine.cart, mine.locked, mine.builtin], ['Mine', 7.5, false, false, false]);
  assert.ok(mine.size > 100);
  assert.equal((await call('GET', 'level/mine')).body.text, level('mine', 7.5));
});

test('a level that is not locked can be edited by anyone, as often as they like', async () => {
  const { call } = setup();
  await call('PUT', 'level/mine', { text: level('mine', 7, { title: 'First' }) });
  const again = await call('PUT', 'level/mine', { text: level('mine', 8, { title: 'Second' }) });
  assert.equal(again.status, 200);
  const mine = (await call('GET', 'levels')).body.find((l) => l.name === 'mine');
  assert.deepEqual([mine.title, mine.number], ['Second', 8]);
});

test('the levels that ship with the game cannot be saved over', async () => {
  const { call } = setup();
  const res = await call('PUT', 'level/level3', { text: level('level3', 3) });
  assert.equal(res.status, 403);
  assert.match(res.body.error, /locked.*comes with the game/);
});

test('a locked level can be read but not saved over, and an unlocked one can again', async () => {
  const { call, admin } = setup();
  await call('PUT', 'level/mine', { text: level('mine', 7) });
  const locked = await call('POST', 'admin/lock', { name: 'mine', locked: true }, admin());
  assert.equal(locked.status, 200);
  assert.equal(locked.body.find((l) => l.name === 'mine').locked, true);
  assert.equal((await call('GET', 'level/mine')).status, 200);
  const refused = await call('PUT', 'level/mine', { text: level('mine', 7, { title: 'Changed' }) });
  assert.equal(refused.status, 403);
  assert.match(refused.body.error, /mine is locked/);
  assert.equal((await call('GET', 'levels')).body.find((l) => l.name === 'mine').title, 'Mine');
  await call('POST', 'admin/lock', { name: 'mine', locked: false }, admin());
  assert.equal((await call('PUT', 'level/mine', { text: level('mine', 7, { title: 'Changed' }) })).status, 200);
});

test('a level locked at the very moment someone saves it is not overwritten', async () => {
  const { call, db } = setup();
  await call('PUT', 'level/mine', { text: level('mine', 7) });
  // lock it between the worker reading the list and writing: the write itself must refuse
  const orig = db.prepare.bind(db);
  let done = false;
  db.prepare = (sql) => {
    if (!done && sql.startsWith('INSERT INTO levels')) {
      done = true;
      db.exec("UPDATE levels SET locked = 1 WHERE name = 'mine'");
    }
    return orig(sql);
  };
  const res = await call('PUT', 'level/mine', { text: level('mine', 7, { title: 'Sneaky' }) });
  assert.equal(res.status, 403);
  assert.match(res.body.error, /just locked/);
  assert.equal(db.prepare("SELECT title FROM levels WHERE name = 'mine'").get().title, 'Mine');
});

test('two levels cannot have the same number, whoever made them', async () => {
  const { call } = setup();
  const clash = await call('PUT', 'level/mine', { text: level('mine', 3) });
  assert.equal(clash.status, 400);
  assert.match(clash.body.error, /level3 is already level number 3/);
  await call('PUT', 'level/mine', { text: level('mine', 9) });
  const other = await call('PUT', 'level/theirs', { text: level('theirs', 9) });
  assert.equal(other.status, 400);
  assert.match(other.body.error, /mine is already level number 9/);
  assert.equal((await call('PUT', 'level/mine', { text: level('mine', 9, { title: 'Same number, same level' }) })).status, 200);
});

test('a level the game would refuse is not saved', async () => {
  const { call } = setup();
  const broken = level('mine', 7).replace('@', '.');
  const res = await call('PUT', 'level/mine', { text: broken });
  assert.equal(res.status, 400);
  assert.match(res.body.error, /start/);
  assert.equal((await call('GET', 'level/mine')).status, 404);
  assert.equal((await call('PUT', 'level/mine', { text: level('mine', 7).replace('#! cart: no', '#! cart: maybe') })).status, 400);
});

test('names, bodies and the number of levels are limited', async () => {
  const { call, db } = setup();
  for (const bad of ['Mine', '9lives', 'a-b', 'x'.repeat(41)]) assert.equal((await call('PUT', `level/${bad}`, { text: level('x', 7) })).status, 400, bad);
  assert.equal((await call('PUT', 'level/mine', { text: 'x'.repeat(70 * 1024) })).status, 413);
  assert.equal((await call('PUT', 'level/mine', { nope: 1 })).status, 400);
  assert.equal((await call('GET', 'level/nothere')).status, 404);
  const insert = db.prepare("INSERT INTO levels (name, text, number, size) VALUES (?, 'x', ?, 1)");
  for (let i = 0; i < MAX_USER_LEVELS; i++) insert.run(`filler${i}`, 100 + i);
  const full = await call('PUT', 'level/mine', { text: level('mine', 7) });
  assert.equal(full.status, 400);
  assert.match(full.body.error, /room for/);
});

test('writes must come from the editor page', async () => {
  const { call } = setup();
  assert.equal((await call('PUT', 'level/mine', { text: level('mine', 7) }, { 'X-Editor': '0' })).status, 403);
});

test('checking a level says what is wrong without saving anything', async () => {
  const { call } = setup();
  assert.deepEqual((await call('POST', 'check', { text: level('mine', 7), name: 'mine' })).body, { errors: [], problems: [] });
  const bad = (await call('POST', 'check', { text: level('mine', 3), name: 'mine' })).body;
  assert.match(bad.errors[0], /level3 is already/);
  assert.equal((await call('GET', 'level/mine')).status, 404);
});

test('the admin page needs the passphrase', async () => {
  const { call, admin } = setup();
  assert.equal((await call('GET', 'admin/levels')).status, 401);
  assert.equal((await call('GET', 'admin/levels', undefined, admin('wrong'))).status, 401);
  assert.equal((await call('POST', 'admin/lock', { name: 'mine', locked: true }, admin('wrong'))).status, 401);
  const ok = await call('GET', 'admin/levels', undefined, admin());
  assert.equal(ok.status, 200);
  assert.equal(ok.body.length, 6);
});

test('with no passphrase set the admin page stays shut', async () => {
  const { call } = setup({ ADMIN_PASSPHRASE: undefined });
  const res = await call('GET', 'admin/levels', undefined, { Authorization: 'Bearer ' });
  assert.equal(res.status, 503);
});

test('guessing the passphrase is slowed down, and the right one still works for someone who has not been guessing', async () => {
  const { call, admin } = setup();
  const from = (ip, pass) => ({ ...admin(pass), 'CF-Connecting-IP': ip });
  for (let i = 0; i < MAX_FAILS; i++) assert.equal((await call('GET', 'admin/levels', undefined, from('1.1.1.1', `guess${i}`))).status, 401);
  assert.equal((await call('GET', 'admin/levels', undefined, from('1.1.1.1', 'open sesame'))).status, 429, 'even the right one waits');
  assert.equal((await call('GET', 'admin/levels', undefined, from('2.2.2.2', 'open sesame'))).status, 200);
});

test('a right passphrase clears the count of wrong ones', async () => {
  const { call, admin } = setup();
  const from = (pass) => ({ ...admin(pass), 'CF-Connecting-IP': '3.3.3.3' });
  for (let i = 0; i < MAX_FAILS - 1; i++) await call('GET', 'admin/levels', undefined, from('nope'));
  assert.equal((await call('GET', 'admin/levels', undefined, from('open sesame'))).status, 200);
  for (let i = 0; i < MAX_FAILS - 1; i++) assert.equal((await call('GET', 'admin/levels', undefined, from('nope'))).status, 401);
  assert.equal((await call('GET', 'admin/levels', undefined, from('open sesame'))).status, 200);
});

test('only levels people made can be locked or unlocked, and only ones that exist', async () => {
  const { call, admin } = setup();
  assert.equal((await call('POST', 'admin/lock', { name: 'level2', locked: false }, admin())).status, 400);
  assert.equal((await call('POST', 'admin/lock', { name: 'ghost', locked: true }, admin())).status, 404);
  assert.equal((await call('POST', 'admin/lock', { name: 'mine' }, admin())).status, 400);
});

test('the sprite editor, colours and the emulator belong to the local editor', async () => {
  const { call } = setup();
  assert.equal((await call('PUT', 'sprites', { frames: [] })).status, 403);
  assert.equal((await call('PUT', 'palette', {})).status, 403);
  assert.equal((await call('POST', 'run', { name: 'level1' })).status, 501);
});
