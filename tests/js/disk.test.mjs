// web/diskbuild.mjs: the disk the page makes is the disk tools/lvpack.py and tools/mkatr.py make, byte for byte.
// Needs `task build-disk` (it leaves build/disk/template.json); skipped without it.
import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { parseLevelText, compileLevel, levelMeta, compareLevels, levelSize } from '../../web/model.mjs';
import { buildDisk, diskStatus, levelBody, place, rleZeros, DiskError } from '../../web/diskbuild.mjs';
import { ROOT, tables } from './helpers.mjs';

const TEMPLATE = path.join(ROOT, 'build/disk/template.json');
const have = existsSync(TEMPLATE);
const template = have ? JSON.parse(readFileSync(TEMPLATE, 'utf8')) : null;

/** Every level in assets/levels as the editor compiles it, in play order. */
function shipped() {
  const dir = path.join(ROOT, 'assets/levels');
  return readdirSync(dir)
    .filter((f) => f.endsWith('.txt'))
    .map((f) => {
      const name = f.slice(0, -4);
      const parsed = parseLevelText(readFileSync(path.join(dir, f), 'utf8'));
      const meta = levelMeta(parsed.header, name);
      return { name, number: meta.number, compiled: compileLevel(parsed.rows, tables) };
    })
    .sort(compareLevels);
}

/** The same disk from the Python tools: the levels named, or all, in play order. */
function reference(names) {
  const tmp = mkdtempSync(path.join(tmpdir(), 'disk-'));
  try {
    const out = path.join(tmp, 'ref.atr');
    execFileSync('python3', ['-c', `
import json, sys
from pathlib import Path
sys.path.insert(0, 'tools')
import build_assets as ba, lvpack, mkatr
template = json.loads(Path('build/disk/template.json').read_text())
levels = ba.load_levels(Path('assets'), ba.parse_tiles(Path('assets/tiles.txt')))
names = [n for n in sys.argv[2].split(',') if n]
if names:
    levels = ba.select_levels(levels, names)
xex = lvpack.make_xex(template, levels)
disk, _, _ = mkatr.build(xex, None, Path(sys.argv[3]))
Path(sys.argv[1]).write_bytes(disk.to_atr())
Path(sys.argv[1] + '.xex').write_bytes(xex)`, out, names.join(','), tmp], { cwd: ROOT });
    return { atr: readFileSync(out), xex: readFileSync(out + '.xex') };
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
}

const opts = { skip: have ? false : 'run `task build-disk` first' };

for (const [names, order] of [[[], null], [['level5', 'level2'], ['level2', 'level5']], [['level4'], ['level4']]]) {
  test(`the page's disk with ${names.length ? names.join(' and ') : 'every level'} is the tools' disk, byte for byte`, opts, () => {
    const want = reference(names);
    const levels = shipped().filter((l) => !names.length || names.includes(l.name));
    if (order) assert.deepEqual(levels.map((l) => l.name), order, 'play order');
    const got = buildDisk(template, levels.map((l) => l.compiled));
    assert.equal(got.xex.length, want.xex.length, 'the program');
    assert.ok(Buffer.from(got.xex).equals(want.xex), 'the program differs');
    assert.equal(got.atr.length, want.atr.length);
    assert.ok(Buffer.from(got.atr).equals(want.atr), 'the disk differs');
  });
}

test('a level takes the room the editor says it does', opts, () => {
  for (const l of shipped()) assert.equal(levelBody(l.compiled).bytes.length, levelSize(l.compiled), l.name);
});

test('maps are placed in the free areas in order and never split', () => {
  const areas = [[0x1000, 100], [0x2000, 50], [0x3000, 1000]];
  assert.deepEqual(place([60, 30, 40, 5], areas), [0x1000, 0x103c, 0x2000, 0x2028]);
  assert.deepEqual(place([60, 60, 5], areas), [0x1000, 0x3000, 0x303c], 'the 5 would have fitted the first area but the maps have moved on');
  assert.throws(() => place([60, 60, 60], [[0x1000, 100], [0x2000, 70]]), DiskError);
});

test('zero runs are at most 255 long and the 64 bytes past the screen are not stored', () => {
  assert.deepEqual(rleZeros(new Array(1024).fill(0)), [0, 255, 0, 255, 0, 255, 0, 195]);
  assert.deepEqual(rleZeros([5, 0, 0, 7, ...new Array(1020).fill(0)]).slice(0, 5), [5, 0, 2, 7, 0]);
});

test('the disk status says how many levels fit and why not', opts, () => {
  const ok = diskStatus(template, [300, 300]);
  assert.deepEqual([ok.ok, ok.count, ok.bytes], [true, 2, 600]);
  assert.equal(diskStatus(template, new Array(template.max + 1).fill(10)).ok, false);
  const full = diskStatus(template, new Array(30).fill(500));
  assert.equal(full.ok, false);
  assert.match(full.reason, /do not fit/);
});
