// Make a disk image of the game with the levels you pick, in the page. This is tools/lvpack.py (putting the levels into the
// program) and tools/mkatr.py (putting the program on a DOS 2 disk with its own boot sectors) written again; the tests build the
// same disk both ways and compare every byte (tests/js/disk.test.mjs).
//
// The program itself is not rebuilt: `task build-disk` leaves a template (build/disk/template.json: the program with no maps in
// it, the boot sectors, where the level tables are and which areas of memory are free for maps), and the page fills it in.

import { COLS, ROWS } from './model.mjs';

export const TABLES = ['level_lo', 'level_hi', 'level_items', 'level_pg_lo', 'level_pg_hi', 'level_bl_lo', 'level_bl_hi',
  'level_sl_lo', 'level_sl_hi', 'level_lk_lo', 'level_lk_hi', 'level_sx', 'level_sy'];
const RUNAD = 0x02e0;
const SECTOR = 128;
const DATA = 125; // file bytes in a sector
const SECTORS = 720;
const VTOC = 360;
const DIR_FIRST = 361;
const DIR_LAST = 368;
const BOOT_LAST = 3;
const USABLE = 719;
const FIRST_OFFSET = 9; // in the boot sectors: the word that holds AUTORUN.SYS's first sector

export class DiskError extends Error {}

const unb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));

/** A playfield in zero-run encoding: a 0 is followed by how many zeros to write (1-255); any other byte is itself. */
export function rleZeros(map) {
  const out = [];
  const n = COLS * ROWS;
  for (let i = 0; i < n; ) {
    if (map[i] === 0) {
      let count = 0;
      while (i < n && map[i] === 0 && count < 255) {
        i++;
        count++;
      }
      out.push(0, count);
    } else out.push(map[i++]);
  }
  return out;
}

/** What one level takes in memory: its map, its start and its tables (lvpack.py level_body). {bytes, at: where its pegs, blades, slides and links start}. */
export function levelBody(c) {
  const out = rleZeros(c.map);
  out.push(...c.spawn);
  const at = { pegs: out.length };
  out.push(c.pegs.length);
  for (const p of c.pegs) out.push(...p);
  at.blades = out.length;
  const blades = c.bladesRaw || c.blades; // (unset delays stay 255: the game copies the first blade's)
  out.push(blades.length);
  for (const b of blades) out.push(b.c, b.r, b.off === null ? 255 : b.off);
  at.slides = out.length;
  out.push(c.slides.length);
  for (const s of c.slides) out.push(s.c, s.r, s.len | (s.dir << 4) | (s.horiz << 6) | (s.linked ? 128 : 0));
  at.links = out.length;
  out.push(c.buttons.length);
  for (const [col, row, len, g] of c.buttons) out.push(col, row, len, g);
  out.push(c.links.length);
  for (const [t, g, x, y, z] of c.links) out.push((t << 4) | g, x, y, z);
  out.push(c.gravs.length);
  for (const [col, row, w, h] of c.gravs) out.push(col, row, w, h);
  return { bytes: out, at };
}

/** Where maps of these sizes go in the free `areas` ([start, size] each), in order: none is split, and once the maps have moved on to the next area they do not come back. */
export function place(sizes, areas) {
  const addrs = [];
  let area = 0;
  let used = 0;
  sizes.forEach((size, i) => {
    while (area < areas.length && used + size > areas[area][1]) {
      area++;
      used = 0;
    }
    if (area >= areas.length) {
      const total = sizes.reduce((a, b) => a + b, 0);
      const room = areas.reduce((a, b) => a + b[1], 0);
      throw new DiskError(`the levels do not fit: ${sizes.length} levels need ${total} bytes (none is split between two areas of free memory), the disk has room for ${room}; level ${i + 1} is the first with no room`);
    }
    addrs.push(areas[area][0] + used);
    used += size;
  });
  return addrs;
}

/**
 * The segments that carry these levels (compiled, in play order): the filled in tables and the maps in the free areas.
 * [[address, Uint8Array]]
 */
export function pack(template, levels) {
  const maxn = template.max;
  if (!levels.length) throw new DiskError('no levels selected');
  if (levels.length > maxn) throw new DiskError(`${levels.length} levels: the game's tables have room for ${maxn}`);
  const bodies = levels.map(levelBody);
  const areas = template.areas;
  const addrs = place(bodies.map((b) => b.bytes.length), areas);
  const cols = Object.fromEntries(TABLES.map((name) => [name, new Array(maxn).fill(0)]));
  levels.forEach((lv, i) => {
    const base = addrs[i];
    cols.level_lo[i] = base & 255;
    cols.level_hi[i] = base >> 8;
    cols.level_items[i] = lv.items;
    for (const [key, part] of [['pg', 'pegs'], ['bl', 'blades'], ['sl', 'slides'], ['lk', 'links']]) {
      const where = base + bodies[i].at[part];
      cols[`level_${key}_lo`][i] = where & 255;
      cols[`level_${key}_hi`][i] = where >> 8;
    }
    cols.level_sx[i] = lv.spawn[0] * 4;
    cols.level_sy[i] = lv.spawn[1] * 8;
  });
  const table = [];
  for (const name of TABLES) table.push(...cols[name]);
  table.push(levels.length, Math.min(template.demo, levels.length));
  const segs = [[template.tables, Uint8Array.from(table)]];
  for (const [start, size] of areas) {
    const mine = addrs.map((a, i) => [a, bodies[i].bytes]).filter(([a]) => a >= start && a < start + size);
    if (!mine.length) continue;
    const end = Math.max(...mine.map(([a, b]) => a + b.length));
    const blob = new Uint8Array(end - start);
    for (const [a, b] of mine) blob.set(b, a - start);
    segs.push([start, blob]);
  }
  return segs;
}

function segment(addr, data) {
  const out = new Uint8Array(4 + data.length);
  const end = addr + data.length - 1;
  out.set([addr & 255, addr >> 8, end & 255, end >> 8]);
  out.set(data, 4);
  return out;
}

/** The program with these levels in it, as a binary load file. */
export function makeXex(template, levels) {
  const segs = [...template.segments.map(([a, b]) => [a, unb64(b)]), ...pack(template, levels)].sort((a, b) => a[0] - b[0]);
  const parts = [Uint8Array.of(0xff, 0xff), ...segs.map(([a, d]) => segment(a, d)), segment(RUNAD, Uint8Array.of(template.run & 255, template.run >> 8))];
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) {
    out.set(p, at);
    at += p.length;
  }
  return out;
}

/** A blank single density DOS 2 disk with the boot sectors and `xex` as AUTORUN.SYS (mkatr.py Disk.blank, add_file and boot_sectors), as an .atr file. */
export function makeAtr(template, xex) {
  const data = new Uint8Array(SECTORS * SECTOR);
  const sec = (n) => (n - 1) * SECTOR;
  const vtoc = sec(VTOC);
  const mark = (n, free) => {
    const at = vtoc + 10 + (n >> 3);
    const bit = 0x80 >> (n % 8);
    data[at] = free ? data[at] | bit : data[at] & ~bit & 255;
  };
  data[vtoc] = 2;
  const free = [];
  for (let n = BOOT_LAST + 1; n <= USABLE; n++) if (n !== VTOC && !(n >= DIR_FIRST && n <= DIR_LAST)) free.push(n);
  for (const n of free) mark(n, true);
  data.set([free.length & 255, free.length >> 8, free.length & 255, free.length >> 8], vtoc + 1);
  const need = Math.ceil(xex.length / DATA);
  if (need > free.length) throw new DiskError(`AUTORUN.SYS needs ${need} sectors and the disk has ${free.length} free`);
  const mine = free.slice(0, need);
  const slot = 0;
  mine.forEach((n, k) => {
    const part = xex.subarray(k * DATA, (k + 1) * DATA);
    const next = k + 1 < need ? mine[k + 1] : 0;
    const at = sec(n);
    data.set(part, at);
    data.set([(slot << 2) | (next >> 8), next & 255, part.length], at + DATA);
    mark(n, false);
  });
  const left = free.length - need;
  data.set([left & 255, left >> 8], vtoc + 3);
  const name = 'AUTORUN SYS';
  const entry = sec(DIR_FIRST) + slot * 16;
  data.set([0x40 | 0x02, need & 255, need >> 8, mine[0] & 255, mine[0] >> 8, ...[...name].map((ch) => ch.charCodeAt(0))], entry);
  const boot = unb64(template.boot);
  data.set(boot, 0);
  data[FIRST_OFFSET] = mine[0] & 255;
  data[FIRST_OFFSET + 1] = mine[0] >> 8;
  const paragraphs = data.length / 16;
  const out = new Uint8Array(16 + data.length);
  out.set([0x96, 0x02, paragraphs & 255, (paragraphs >> 8) & 255, SECTOR & 255, SECTOR >> 8, paragraphs >> 16]);
  out.set(data, 16);
  return out;
}

/** The disk of these compiled levels (in play order): {atr, xex}. */
export function buildDisk(template, levels) {
  const xex = makeXex(template, levels);
  return { atr: makeAtr(template, xex), xex };
}

/**
 * Whether levels of these sizes (bytes: levelSize in model.mjs; in play order) fit the disk. {ok, count, bytes, room, reason}: `room` is what all the
 * free areas hold in all (a level is never split between two, so a little less may be usable).
 */
export function diskStatus(template, sizes) {
  const room = template.areas.reduce((a, b) => a + b[1], 0);
  const bytes = sizes.reduce((a, b) => a + b, 0);
  const out = { count: sizes.length, bytes, room, ok: true, reason: '' };
  if (sizes.length > template.max) return { ...out, ok: false, reason: `the game's tables have room for ${template.max} levels` };
  try {
    place(sizes, template.areas);
  } catch (e) {
    return { ...out, ok: false, reason: e.message };
  }
  return out;
}
