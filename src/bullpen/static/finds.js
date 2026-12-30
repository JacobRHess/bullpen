import { make, place, put } from './dom.js';
import { post } from './post.js';
import { ago } from './status.js';
import { teamColour } from './teams.js';
import { whereOf } from './talk-words.js';

// What the released helpers reported. A model wrote it after reading files, so it is only ever shown as text.
const box = globalThis.document?.getElementById('finds');
const ALL = 'All projects';
const ENDS = { working: 'still looking', failed: 'stopped early', recalled: 'called back' };
const NONE = 'Nothing yet. Press Release the swarm to send some out.';
const KEPT = 'The last 50. All are kept in your user folder, in Bullpen Memories, Chudling reports.';

// Reports --------------------------------------------------------------------------

/** What the office needs to know of each helper: how much it has handed in, and whether it failed. */
export const handedIn = (reports) => new Map(reports.map((r) => [r.id, { found: r.findings.length, failed: r.state === 'failed' }]));

// A helper whose lead left joins another one. What the first had got stays with the first.
const gotBy = (r, f) => f.helped ?? r.helped;
// Neither given to its lead nor put away by the user.
const open = (f) => !f.given && !f.aside;

/** How many findings each lead has yet to be given. */
export function countByLead(reports) {
  const counts = new Map();
  for (const r of reports) for (const f of r.findings) {
    const lead = gotBy(r, f);
    if (lead && open(f)) counts.set(lead, (counts.get(lead) ?? 0) + 1);
  }
  return counts;
}

// One that was cut off left a change too, but nobody finished it.
const isDone = (f) => f.work && !f.cut;

/** How many jobs were done for each lead that it has yet to be given. */
export function jobsByLead(reports) {
  const counts = new Map();
  for (const r of reports) for (const f of r.findings) if (isDone(f) && open(f) && gotBy(r, f)) counts.set(gotBy(r, f), (counts.get(gotBy(r, f)) ?? 0) + 1);
  return counts;
}

const JOBS = 'jobs';
const didIt = (r) => r.findings.find((f) => isDone(f) && open(f));

/**
 * The reports in the order in which they are worth reading: finished jobs that nobody was given yet, then those of each
 * agent together, the one with the newest first. Those that found nothing come last among them. [{key, name, reports}]
 */
export function grouped(reports) {
  const groups = new Map();
  for (const r of reports) {
    const key = didIt(r) ? JOBS : r.helped ?? `in ${r.project}`;
    if (!groups.has(key)) groups.set(key, { key, name: key === JOBS ? 'Finished jobs' : r.helped_name ?? r.place, reports: [] });
    groups.get(key).reports.push(r);
  }
  for (const g of groups.values()) g.reports.sort((a, b) => Boolean(b.findings.length) - Boolean(a.findings.length));
  return [...groups.values()].sort((a, b) => (b.key === JOBS) - (a.key === JOBS));
}

const wordsOf = (r) => r.say || r.error || 'Called back before it could report.';

export function asText(r) {
  const found = r.findings.map((f, i) => `${i + 1}. ${f.title}\n${whereOf(f)}\n${f.detail}`);
  return [`${r.name}, in ${r.place}. Written by a read-only helper that ran nothing, so check it before you act on it.`, wordsOf(r), ...found].join('\n\n');
}

// The list ---------------------------------------------------------------------------

let here = new Set();
let all = [], counts = new Map(), jobs = new Map(), out = 0, project = ALL;
const rows = new Map(), groups = new Map(), folds = new Map(), dismissed = new Set(), opened = new Map();

/** How many findings wait to be given to this lead. */
export const findsOf = (lead) => counts.get(lead) ?? 0;

/** How many finished jobs wait to be given to this lead. */
export const jobsOf = (lead) => jobs.get(lead) ?? 0;

const say = (row, words) => put(row.answer, words);

// The server hears of it once, and until it has answered the page remembers by itself.
function read(r) {
  if (!r.new || opened.get(r.id) === keyOf(r)) return;
  opened.set(r.id, keyOf(r));
  render();
  post('api/reports/seen', { ids: [r.id] }).catch(() => { opened.delete(r.id); render(); });
}
const keyOf = (r) => `${r.findings.length} ${(r.say ?? '').length}`;
const toGive = (r) => new Set(r.findings.filter((f) => !f.given && here.has(gotBy(r, f))).map((f) => gotBy(r, f)));
const isNew = (r) => r.new && opened.get(r.id) !== keyOf(r);

async function copy(row) {
  try {
    await navigator.clipboard.writeText(asText(row.report));
    say(row, 'Copied');
  } catch (error) {
    console.error('Copying a report failed', error);
    say(row, 'The browser did not allow copying. Select the text instead.');
  }
}

async function dismiss(row) {
  const { id } = row.report, next = row.item.nextElementSibling ?? row.item.previousElementSibling;
  row.away.disabled = true;
  try {
    await post('api/reports/dismiss', { id });
    dismissed.add(id);
    render();
    (next?.querySelector('summary') ?? box.querySelector('summary')).focus({ preventScroll: true });
  } catch (error) {
    say(row, error.message);
  }
  row.away.disabled = false;
}

function rowFor(r, now) {
  let row = rows.get(r.id);
  if (!row) {
    const parts = { mark: make('span', 'new', 'New'), title: make('span', 'gist'), about: make('small'), body: make('div', 'body'), answer: make('small', 'answer') };
    parts.copy = make('button', 'key', 'Copy');
    parts.away = make('button', 'key', 'Dismiss');
    parts.give = make('button', 'key', 'Give it to its agent');
    parts.answer.setAttribute('role', 'status');
    parts.item = make('details', 'report', make('summary', '', parts.mark, parts.title, parts.about), parts.body, make('div', 'acts', parts.give, parts.copy, parts.away, parts.answer));
    row = parts;
    rows.set(r.id, row);
    row.item.addEventListener('toggle', () => { if (row.item.open) read(row.report); });
    row.item.addEventListener('click', () => { if (row.item.open) read(row.report); });
    row.copy.addEventListener('click', () => copy(row));
    row.away.addEventListener('click', () => dismiss(row));
    row.give.addEventListener('click', () => dispatchEvent(new CustomEvent('bullpen-show', { detail: { id: [...toGive(row.report)][0], finds: true } })));
  }
  const key = `${keyOf(r)} ${r.helped_name} ${r.findings.filter((f) => f.given).length}`;
  if (row.shown !== key) {
    row.shown = key;
    say(row, '');
    row.body.replaceChildren(make('small', '', `${r.name}${r.helped_name ? `, beside ${r.helped_name}` : ''}`), make('p', '', wordsOf(r)), ...r.findings.map((f) => make('div', 'found', make('p', '', f.title), make('small', '', `${whereOf(f)}${f.given ? '. Given to its agent' : ''}`), make('p', '', f.detail))));
  }
  row.report = r;
  row.mark.hidden = !isNew(r);
  row.give.hidden = !toGive(r).size;
  row.away.hidden = r.state === 'working';
  const job = didIt(r), n = r.findings.length;
  put(row.title, (job ?? r.findings[0])?.title.replace(/^Did it: /, '') ?? wordsOf(r));
  const facts = [job ? `for ${r.helped_name ?? r.place}` : r.place, job ? `${job.work.count} file${job.work.count === 1 ? '' : 's'}` : n ? `${n} finding${n === 1 ? '' : 's'}` : 'nothing found', ENDS[r.state], `${ago(r.started, now)} ago`];
  put(row.about, facts.filter(Boolean).join(', '));
  return row.item;
}

async function markRead(reports, tell) {
  const fresh = reports.filter(isNew);
  try {
    await post('api/reports/seen', { ids: fresh.map((r) => r.id) });
    for (const r of fresh) opened.set(r.id, keyOf(r));
    tell('');
  } catch (error) { tell(error.message); }
  render();
}

async function dismissRead(reports, tell) {
  try {
    for (const { id } of reports) { await post('api/reports/dismiss', { id }); dismissed.add(id); }
    tell('');
  } catch (error) { tell(error.message); }
  render();
}

function groupFor(g, only, now) {
  let node = groups.get(g.key);
  if (!node) {
    node = { name: make('span', 'whose'), about: make('small'), list: make('div'), read: make('button', 'key', 'Mark read'), away: make('button', 'key'), answer: make('small', 'answer') };
    node.answer.setAttribute('role', 'status');
    node.head = make('summary', '', node.name, node.about);
    node.item = make('details', 'reports-of', node.head, make('div', 'acts', node.read, node.away, node.answer), node.list);
    node.item.dataset.kind = g.key === JOBS ? 'jobs' : 'agent';
    const once = (button, job) => button.addEventListener('click', async () => {
      button.disabled = true;
      await job(node.group.reports, (words) => put(node.answer, words));
      button.disabled = false;
      if (button.hidden || !node.item.isConnected) (node.item.isConnected ? node.head : box.querySelector('summary')).focus({ preventScroll: true });
    });
    once(node.read, markRead);
    once(node.away, (reports, tell) => dismissRead(reports.filter(isOver), tell));
    node.head.addEventListener('click', () => folds.set(g.key, !node.item.open));
    groups.set(g.key, node);
  }
  node.group = g;
  const fresh = g.reports.filter(isNew).length, over = g.reports.filter(isOver).length, open = folds.get(g.key) ?? (only || g.key === JOBS);
  if (node.item.open !== open) node.item.open = open;
  node.item.style.setProperty('--team', (g.key !== JOBS && teamColour(g.key)?.[2]) || 'var(--edge)');
  put(node.name, g.name);
  put(node.about, g.key === JOBS ? String(g.reports.length) : fresh ? `${fresh} new of ${g.reports.length}` : `${g.reports.length} read`);
  node.about.className = fresh ? 'fresh' : '';
  // Finished jobs are put away one by one, so that none is lost by a press that was meant for the pile.
  node.read.hidden = !fresh;
  node.away.hidden = g.key === JOBS || !over;
  put(node.away, `Dismiss ${over} read`);
  place(node.list, g.reports.map((r) => rowFor(r, now)));
  return node.item;
}
const isOver = (r) => !isNew(r) && r.state !== 'working';

const parts = {};
function build() {
  const list = document.getElementById('reports');
  parts.pick = make('select');
  parts.pick.setAttribute('aria-label', 'Show reports of');
  parts.pick.addEventListener('change', () => { project = parts.pick.value; render(); });
  parts.clear = make('button', 'key', 'Mark all read');
  parts.clear.addEventListener('click', async () => {
    parts.clear.disabled = true;
    await markRead(shown(), (words) => put(parts.foot, words || KEPT));
    parts.clear.disabled = false;
  });
  parts.bar = make('div', 'pick', parts.pick, parts.clear);
  parts.rows = make('div');
  parts.none = make('p', '', NONE);
  parts.foot = make('small', '', KEPT);
  list.replaceChildren(parts.bar, parts.rows, parts.none, parts.foot);
}

const kept = () => all.filter((r) => !dismissed.has(r.id));
const shown = () => kept().filter((r) => project === ALL || r.project === project);

function render() {
  if (!parts.rows) build();
  const now = Date.now(), reports = kept(), names = [...new Set(reports.map((r) => r.project))].sort(), fresh = reports.filter(isNew).length;
  if (!names.includes(project)) project = ALL;
  const options = [ALL, ...names];
  if (parts.names !== options.join('\n')) {
    parts.names = options.join('\n');
    parts.pick.replaceChildren(...options.map((name) => Object.assign(make('option', '', name), { value: name })));
  }
  parts.pick.value = project;
  const ids = new Set(reports.map((r) => r.id));
  for (const id of rows.keys()) if (!ids.has(id)) rows.delete(id);
  const piles = grouped(shown());
  for (const key of groups.keys()) if (!piles.some((g) => g.key === key)) groups.delete(key);
  place(parts.rows, piles.map((g) => groupFor(g, piles.length === 1, now)));
  parts.pick.hidden = names.length < 2;
  parts.foot.hidden = !reports.length;
  parts.clear.hidden = !shown().some(isNew);
  parts.bar.hidden = parts.pick.hidden && parts.clear.hidden;
  parts.none.hidden = Boolean(reports.length || out);
  const count = [`${reports.length} report${reports.length === 1 ? '' : 's'}`, fresh && `${fresh} new`, out && `${out} still looking`].filter(Boolean).join(', ');
  put(box.querySelector('h2'), count);
  const tab = box.querySelector('summary b');
  tab.hidden = !fresh;
  put(tab, `${fresh} new`);
  counts = countByLead(reports);
  jobs = jobsByLead(reports);
}

export function listFinds(reports, workers) {
  all = reports;
  here = new Set(workers.map((w) => w.id));
  out = workers.filter((w) => w.id.startsWith('crew:')).length;
  const ids = new Set(reports.map((r) => r.id));
  for (const id of dismissed) if (!ids.has(id)) dismissed.delete(id);
  for (const id of opened.keys()) if (!all.some((r) => r.id === id && r.new)) opened.delete(id);
  render();
}

/** Opens the list at what the helpers of this lead found. */
export function openFinds(lead) {
  const mine = kept().filter((r) => r.findings.some((f) => gotBy(r, f) === lead)), places = new Set(mine.map((r) => r.project));
  project = places.size === 1 ? [...places][0] : ALL;
  box.open = true;
  render();
  const row = rows.get(mine[0]?.id), pile = row && grouped(shown()).find((g) => g.reports.includes(mine[0]));
  if (pile) { folds.set(pile.key, true); render(); }
  if (row) { row.item.open = true; row.item.scrollIntoView({ block: 'nearest' }); }
}
