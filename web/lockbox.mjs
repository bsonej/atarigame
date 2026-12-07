// The page that locks levels (worker/src/api.mjs, /api/admin/*). Not linked from the editor; the passphrase protects it.

const $ = (id) => document.getElementById(id);
const KEY = 'factoryEditor.admin';

function say(text, bad = false) {
  $('msg').textContent = text;
  $('msg').className = bad ? 'help tight bad' : 'help tight';
}

async function api(path, method = 'GET', body = null) {
  let res;
  try {
    res = await fetch(`/api/${path}`, {
      method,
      headers: { 'X-Editor': '1', 'Content-Type': 'application/json', Authorization: `Bearer ${$('pass').value}` },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error('cannot reach the server');
  }
  if (res.status === 404 && path.startsWith('admin/')) throw new Error('this copy of the editor has no level locks: they are in the shared editor on the web');
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `${res.status} ${res.statusText}`);
  return data;
}

function show(levels) {
  const rows = $('rows');
  rows.textContent = '';
  for (const lv of levels) {
    const tr = document.createElement('tr');
    tr.className = lv.locked ? 'locked' : '';
    const cell = (text, cls = '') => {
      const td = document.createElement('td');
      td.className = cls;
      td.textContent = text;
      tr.append(td);
      return td;
    };
    cell(lv.number, 'num');
    cell(lv.name, 'name');
    cell(lv.title);
    cell(lv.builtin ? 'comes with the game' : (lv.updated || '').replace('T', ' '), 'state');
    const td = cell('');
    if (lv.builtin) {
      td.textContent = 'always locked';
      td.className = 'state';
    } else {
      const box = document.createElement('input');
      box.type = 'checkbox';
      box.checked = lv.locked;
      box.setAttribute('aria-label', `Lock ${lv.name}`);
      box.addEventListener('change', async () => {
        box.disabled = true;
        try {
          show(await api('admin/lock', 'POST', { name: lv.name, locked: box.checked }));
          say(`${lv.name} is ${box.checked ? 'locked' : 'unlocked'}.`);
        } catch (e) {
          box.checked = !box.checked;
          box.disabled = false;
          say(e.message, true);
        }
      });
      td.append(box);
    }
    rows.append(tr);
  }
  $('table').hidden = false;
}

async function open() {
  say('');
  try {
    const levels = await api('admin/levels');
    sessionStorage.setItem(KEY, $('pass').value);
    show(levels);
    const mine = levels.filter((l) => !l.builtin);
    say(`${levels.length} levels, ${mine.length} made here, ${mine.filter((l) => l.locked).length} of them locked.`);
  } catch (e) {
    $('table').hidden = true;
    sessionStorage.removeItem(KEY);
    say(e.message, true);
  }
}

$('open').addEventListener('click', open);
$('pass').addEventListener('keydown', (e) => e.key === 'Enter' && open());
const saved = sessionStorage.getItem(KEY);
if (saved) {
  $('pass').value = saved;
  open();
}
