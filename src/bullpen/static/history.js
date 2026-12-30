// Everything the Memorizer ever saved, to look through and read.
import { make } from './dom.js';
import { post } from './post.js';
import { readable } from './readable.js';

const TOOLS = { claude: 'Claude Code', codex: 'Codex', opencode: 'OpenCode' };
const box = globalThis.document?.getElementById('history');
const key = (words, act) => { const b = make('button', 'key', words); b.type = 'button'; b.addEventListener('click', act); return b; };
let all = [], notes = '', chosen = null, find, shelf, page, asked = 0;

async function get(path) {
  let r;
  try { r = await fetch(path, { signal: AbortSignal.timeout(20e3) }); } catch { throw new Error('The bullpen server does not answer.'); }
  if (!r.ok) throw new Error(r.status === 404 ? 'It is no longer where it was saved.' : (await r.text()) || `The server answered ${r.status}.`);
  return r.json();
}

function build() {
  if (find) return;
  const title = make('h2', '', 'Memorizer');
  title.id = 'history-title';
  find = make('input');
  Object.assign(find, { type: 'search', placeholder: 'Search by name, project or what it was about' });
  find.setAttribute('aria-label', 'Search what is saved');
  find.addEventListener('input', list);
  shelf = make('nav', 'shelf');
  shelf.setAttribute('aria-label', 'Saved sessions');
  page = make('div', 'page');
  page.tabIndex = 0;
  box.append(make('header', '', title, find, key('Close', () => box.close())), shelf, page);
  box.addEventListener('click', (e) => { if (e.target === box) box.close(); });
}

export async function openHistory() {
  build();
  if (!box.open) box.showModal();
  page.replaceChildren(make('p', 'soft', 'Looking through the drawers'));
  try {
    const { memories, left_out: more, broken } = await get('api/memories');
    all = memories;
    notes = [more && `${more} older ones are only in the folder.`, broken && `${broken} could not be read.`].filter(Boolean).join(' ');
  } catch (error) {
    all = [];
    page.replaceChildren(make('p', 'trouble', error.message));
    shelf.replaceChildren();
    return;
  }
  list();
  const again = all.find((m) => m.key === chosen) ?? all[0];
  if (again) show(again, 'handoff'); else page.replaceChildren(make('p', 'soft', 'Nothing is saved yet. Drop an idle agent into the Memorizer, and it will be in here.'));
}

const day = (at) => new Date(at).toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' });
const clock = (at) => new Date(at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

export function matches(memory, words) {
  const text = [memory.title, memory.project, memory.summary, TOOLS[memory.tool]].join(' ').toLowerCase();
  return words.toLowerCase().split(/\s+/).every((w) => text.includes(w));
}

function list() {
  const found = all.filter((m) => matches(m, find.value)), out = [];
  let last = '';
  for (const m of found) {
    const now = day(m.at);
    if (now !== last) out.push(make('h3', '', (last = now)));
    const b = make('button', '', make('b', '', m.title), make('small', '', `${clock(m.at)}, ${[m.project, TOOLS[m.tool] ?? m.tool].filter(Boolean).join(', ')}`), make('small', '', m.summary ?? 'Saved without a handoff'));
    b.dataset.key = m.key;
    b.setAttribute('aria-current', String(m.key === chosen));
    b.addEventListener('click', () => show(m, 'handoff'));
    out.push(b);
  }
  if (!found.length && all.length) out.push(make('p', 'empty', 'Nothing saved fits that.'));
  if (notes) out.push(make('p', 'empty', notes));
  shelf.replaceChildren(...out);
}

async function show(m, what) {
  chosen = m.key;
  for (const b of shelf.querySelectorAll('button')) b.setAttribute('aria-current', String(b.dataset.key === chosen));
  const mine = ++asked, said = make('p', 'soft'), text = make('div', 'read', 'Reading');
  said.setAttribute('role', 'status');
  const copy = key('Copy the command that brings it back', async () => {
    try { await navigator.clipboard.writeText(m.resume); said.textContent = `Copied. Run it in ${m.folder ?? 'its folder'}: ${m.resume}`; } catch { said.textContent = `It could not be copied. Here it is: ${m.resume}`; }
  });
  const open = key('Open folder', () => post('api/memorize/open', { key: m.key }).catch((error) => { said.textContent = error.message; }));
  const other = what === 'handoff' ? key('Read the whole transcript', () => show(m, 'transcript')) : key('Back to the handoff', () => show(m, 'handoff'));
  page.replaceChildren(make('h2', '', m.title), make('p', 'soft', `${day(m.at)}, ${clock(m.at)}. ${[TOOLS[m.tool] ?? m.tool, m.project, m.steps && `${m.steps.toLocaleString()} steps`].filter(Boolean).join(', ')}`), make('div', 'row-of-keys', other, open, ...(m.resume ? [copy] : [])), said, text);
  page.scrollTop = 0;
  try {
    const found = await get(`api/memories/one?key=${encodeURIComponent(m.key)}&what=${what}`);
    if (mine !== asked) return;
    if (found.text === null) text.replaceChildren(make('p', '', what === 'handoff' ? 'No handoff was written for this one. The transcript has everything.' : 'The transcript is missing.'));
    else text.replaceChildren(...readable(found.text), ...(found.cut ? [make('p', '', 'The rest is in the file. It is too long to show here.')] : []));
  } catch (error) {
    if (mine === asked) text.replaceChildren(make('p', 'trouble', error.message));
  }
}
