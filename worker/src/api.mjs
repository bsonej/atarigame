// The hosted editor's API: what tools/editor_server.py answers on your machine, with the levels in a D1 database that everyone shares.
//
//   GET  /api/tiles | sprites | palette | disk   the editor's data (web/data/*.json: tools/export_pages.py writes it)
//   GET  /api/levels                             every level, in play order (by number): the ones that ship with the game and the ones people made
//   GET  /api/level/<name>                       one level file
//   PUT  /api/level/<name>                       save it (validated like the local server does), unless the level is locked   body {"text": "..."}
//   POST /api/check                              validate without saving   body {"text": "...", "name": "level6"}
//   GET  /api/admin/levels                       the same list with when each was saved (admin passphrase)
//   POST /api/admin/lock                         lock or unlock a level (admin passphrase)   body {"name": "level9", "locked": true}
//
// Anyone can read every level and save any level that is not locked. A locked level (and every level that ships with the game) can
// be read, played and duplicated but not saved over. The admin passphrase is the ADMIN_PASSPHRASE secret; it is sent as
// "Authorization: Bearer ...", never in a cookie, so a page on another site cannot make the browser use it.

import { makeTables, parseLevelText, compileLevel, levelMeta, levelSize, titleOf, cartStatus, compareLevels } from '../../web/model.mjs';

export const NAME_RE = /^[a-z][a-z0-9_]{0,39}$/;
export const MAX_BODY = 64 * 1024;
export const MAX_USER_LEVELS = 200; // levels people made: the database is not for everything
export const MAX_FAILS = 5; // wrong passphrases in a row (per address) before it has to wait
export const FAIL_WINDOW = 10 * 60; // seconds

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

const json = (status, obj) =>
  new Response(JSON.stringify(obj), { status, headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' } });

// ---- the data that ships with the site ----------------------------------------------------------

const cache = new Map(); // by path: the files only change with a deployment

async function asset(env, request, path) {
  if (!cache.has(path)) {
    const res = await env.ASSETS.fetch(new Request(new URL(path, request.url)));
    if (!res.ok) throw new ApiError(res.status === 404 ? 404 : 502, `the site has no ${path}: run tools/export_pages.py and deploy again`);
    cache.set(path, await res.json());
  }
  return cache.get(path);
}

async function tilesApi(env, request) {
  return { ...(await asset(env, request, '/data/tiles.json')), hosted: true };
}

async function tables(env, request) {
  if (!cache.has('tables')) cache.set('tables', makeTables(await asset(env, request, '/data/tiles.json')));
  return cache.get('tables');
}

// ---- levels ----------------------------------------------------------------------------------------

/** The levels that come with the game: always locked. */
async function builtins(env, request) {
  const list = await asset(env, request, '/data/levels.json');
  return list.map((l) => ({ name: l.name, title: l.title || '', number: l.number, cart: !!l.cart, size: l.size ?? null, locked: true, builtin: true }));
}

async function userLevels(env) {
  const { results } = await env.DB.prepare('SELECT name, title, number, cart, size, locked, updated_at FROM levels').all();
  return results.map((r) => ({ name: r.name, title: r.title, number: r.number, cart: !!r.cart, size: r.size, locked: !!r.locked, builtin: false, updated: r.updated_at }));
}

/** Every level in play order, each with its place (`index`, from 1). */
export async function allLevels(env, request) {
  const fixed = await builtins(env, request);
  const names = new Set(fixed.map((l) => l.name));
  const list = [...fixed, ...(await userLevels(env)).filter((l) => !names.has(l.name))].sort(compareLevels);
  list.forEach((l, i) => (l.index = i + 1));
  return list;
}

function checkName(name) {
  if (!NAME_RE.test(name)) throw new ApiError(400, 'a level name is lowercase letters, digits and underscores, starting with a letter (e.g. level6)');
  return name;
}

/** Throw a 400 if the editor would refuse this level; else {meta, size, title}. */
async function validate(env, request, name, text, others) {
  const parsed = parseLevelText(text);
  const meta = levelMeta(parsed.header, name || 'level');
  const compiled = compileLevel(parsed.rows, await tables(env, request));
  const problem = parsed.errors[0] || meta.errors[0] || compiled.errors[0]?.msg;
  if (problem) throw new ApiError(400, typeof problem === 'string' ? problem : problem.msg);
  const size = levelSize(compiled);
  if (name) {
    const clash = others.find((o) => o.number === meta.number);
    if (clash) throw new ApiError(400, `${clash.name} is already level number ${meta.number}: the numbers say what order the levels are played in, so give this one its own`);
    if (meta.cart) {
      const limits = (await asset(env, request, '/data/tiles.json')).cart;
      const flagged = [...others.filter((o) => o.cart && Number.isFinite(o.size)), { name, number: meta.number, cart: true, size }];
      const status = cartStatus(flagged, limits);
      if (!status.ok) throw new ApiError(400, `it cannot go in the cartridge: ${status.reason}`);
    }
  }
  return { meta, size, title: titleOf(parsed.header) };
}

async function readLevel(env, request, name) {
  checkName(name);
  if ((await builtins(env, request)).some((l) => l.name === name)) return (await asset(env, request, `/data/level/${name}.json`)).text;
  const row = await env.DB.prepare('SELECT text FROM levels WHERE name = ?').bind(name).first();
  if (!row) throw new ApiError(404, `no level called ${name}`);
  return row.text;
}

async function saveLevel(env, request, name, text) {
  checkName(name);
  if (!text.endsWith('\n')) text += '\n';
  const levels = await allLevels(env, request);
  const mine = levels.find((l) => l.name === name);
  if (mine?.locked) throw new ApiError(403, `${name} is locked${mine.builtin ? ' (it comes with the game)' : ''}: you can play it and duplicate it, but not save over it. Save your own copy under another name.`);
  const { meta, size, title } = await validate(env, request, name, text, levels.filter((l) => l.name !== name));
  if (!mine && levels.filter((l) => !l.builtin).length >= MAX_USER_LEVELS) throw new ApiError(400, `there are already ${MAX_USER_LEVELS} levels made here: that is all there is room for`);
  let res;
  try {
    // the WHERE keeps a level that was locked a moment ago from being overwritten
    res = await env.DB.prepare(
      `INSERT INTO levels (name, text, title, number, cart, size) VALUES (?, ?, ?, ?, ?, ?)
       ON CONFLICT(name) DO UPDATE SET text = excluded.text, title = excluded.title, number = excluded.number, cart = excluded.cart,
         size = excluded.size, updated_at = datetime('now') WHERE levels.locked = 0`,
    ).bind(name, text, title, meta.number, meta.cart ? 1 : 0, size).run();
  } catch (e) {
    if (/UNIQUE constraint failed: levels\.number/.test(String(e.message))) throw new ApiError(400, `another level is already number ${meta.number}: give this one its own`);
    throw e;
  }
  if (!res.meta.changes) throw new ApiError(403, `${name} was just locked: save your own copy under another name`);
  const index = (await allLevels(env, request)).find((l) => l.name === name).index;
  return { ok: true, name, path: `shared levels / ${name}`, index, problems: [] };
}

// ---- the admin page ------------------------------------------------------------------------------

async function safeEqual(a, b) {
  const enc = new TextEncoder();
  const [x, y] = (await Promise.all([crypto.subtle.digest('SHA-256', enc.encode(a)), crypto.subtle.digest('SHA-256', enc.encode(b))])).map((d) => new Uint8Array(d));
  let diff = 0;
  for (let i = 0; i < x.length; i++) diff |= x[i] ^ y[i];
  return diff === 0;
}

async function requireAdmin(request, env) {
  if (!env.ADMIN_PASSPHRASE) throw new ApiError(503, 'the admin passphrase is not set: run `wrangler secret put ADMIN_PASSPHRASE`');
  const ip = request.headers.get('CF-Connecting-IP') || 'unknown';
  const now = Math.floor(Date.now() / 1000);
  const row = await env.DB.prepare('SELECT count, since FROM auth_fail WHERE ip = ?').bind(ip).first();
  const recent = row && now - row.since < FAIL_WINDOW;
  if (recent && row.count >= MAX_FAILS) throw new ApiError(429, 'too many wrong passphrases: wait a few minutes');
  const given = (request.headers.get('Authorization') || '').replace(/^Bearer\s+/i, '');
  if (!(await safeEqual(given, env.ADMIN_PASSPHRASE))) {
    await env.DB.prepare(
      `INSERT INTO auth_fail (ip, count, since) VALUES (?, 1, ?)
       ON CONFLICT(ip) DO UPDATE SET count = CASE WHEN ? - since < ? THEN count + 1 ELSE 1 END, since = CASE WHEN ? - since < ? THEN since ELSE ? END`,
    ).bind(ip, now, now, FAIL_WINDOW, now, FAIL_WINDOW, now).run();
    throw new ApiError(401, 'wrong passphrase');
  }
  if (row) await env.DB.prepare('DELETE FROM auth_fail WHERE ip = ?').bind(ip).run();
}

async function setLock(env, request, name, locked) {
  checkName(name);
  if ((await builtins(env, request)).some((l) => l.name === name)) throw new ApiError(400, `${name} comes with the game: it is always locked`);
  const res = await env.DB.prepare('UPDATE levels SET locked = ? WHERE name = ?').bind(locked ? 1 : 0, name).run();
  if (!res.meta.changes) throw new ApiError(404, `no level called ${name}`);
}

// ---- routing -----------------------------------------------------------------------------------------

async function readJson(request) {
  const raw = await request.text();
  if (raw.length > MAX_BODY) throw new ApiError(413, 'that is too big to be a level');
  let body;
  try {
    body = JSON.parse(raw || '{}');
  } catch {
    throw new ApiError(400, 'the body is not JSON');
  }
  if (!body || typeof body !== 'object' || Array.isArray(body)) throw new ApiError(400, 'the body must be a JSON object');
  return body;
}

async function route(request, env) {
  const url = new URL(request.url);
  const path = decodeURIComponent(url.pathname.slice('/api/'.length));
  const method = request.method;
  if (method !== 'GET' && request.headers.get('X-Editor') !== '1') throw new ApiError(403, 'this API is for the editor page');

  if (method === 'GET') {
    if (path === 'tiles') return json(200, await tilesApi(env, request));
    if (['sprites', 'palette', 'disk'].includes(path)) return json(200, await asset(env, request, `/data/${path}.json`));
    if (path === 'levels') return json(200, await allLevels(env, request));
    if (path.startsWith('level/')) {
      const name = path.slice('level/'.length);
      return json(200, { name, text: await readLevel(env, request, name) });
    }
    if (path === 'admin/levels') {
      await requireAdmin(request, env);
      return json(200, await allLevels(env, request));
    }
  }
  if (method === 'PUT' && path.startsWith('level/')) {
    const text = (await readJson(request)).text;
    if (typeof text !== 'string') throw new ApiError(400, 'send {"text": "..."}');
    return json(200, await saveLevel(env, request, path.slice('level/'.length), text));
  }
  if (method === 'POST' && path === 'check') {
    const { text, name } = await readJson(request);
    if (typeof text !== 'string') throw new ApiError(400, 'send {"text": "..."}');
    if (name !== undefined && name !== null && typeof name !== 'string') throw new ApiError(400, 'the name must be a string');
    try {
      const levels = name ? (checkName(name), (await allLevels(env, request)).filter((l) => l.name !== name)) : [];
      await validate(env, request, name || null, text, levels);
      return json(200, { errors: [], problems: [] });
    } catch (e) {
      if (e instanceof ApiError && e.status === 400) return json(200, { errors: [e.message], problems: [] });
      throw e;
    }
  }
  if (method === 'POST' && path === 'admin/lock') {
    await requireAdmin(request, env);
    const { name, locked } = await readJson(request);
    if (typeof name !== 'string' || typeof locked !== 'boolean') throw new ApiError(400, 'send {"name": "...", "locked": true}');
    await setLock(env, request, name, locked);
    return json(200, await allLevels(env, request));
  }
  if (method === 'POST' && path === 'run') throw new ApiError(501, 'Run in emulator needs the local editor (task editor): this one is hosted');
  if (['sprites', 'palette'].includes(path)) throw new ApiError(403, 'the sprite and colour editor only saves in the local editor (task editor)');
  throw new ApiError(404, 'no such API route');
}

export async function handle(request, env) {
  try {
    return await route(request, env);
  } catch (e) {
    if (e instanceof ApiError) return json(e.status, { error: e.message });
    console.error(e);
    return json(500, { error: 'something went wrong on the server' });
  }
}
