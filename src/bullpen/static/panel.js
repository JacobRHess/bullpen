import { DEPARTMENTS, STATUS, roomOf } from './palette.js';
import { CHAR_W, CHAR_H, CHAR_FOOT, drawCharacter, lookFor } from './characters.js';
import { ago, gpuWords, isStale, lookOf, statusText } from './status.js';
import { chudlingPicture } from './chudlings.js';
import { bossOf, topLead, under } from './family.js';
import { dressed, teamColour } from './teams.js';
import { listUsage } from './usage.js';
import { listMemories } from './memorizer.js';
import { closeBrain, openBrain, updateBrain } from './brain.js';
import { make, place, put } from './dom.js';
import { draftFor } from './talk.js';
import { jobsOf } from './finds.js';

const GPU_CELLS = 16;
// What the server calls a source, and the room it fills.
const SOURCE_ROOM = { 'Claude Code': 'claude', Codex: 'codex', OpenCode: 'opencode', Ollama: 'models', ComfyUI: 'images', Apps: 'apps' };
const LABELS = { pid: 'Process ID', gpu_memory: 'GPU memory' };
const ICONS = {
  working: ['#########', '#.......#', '#.##....#', '#...##..#', '#.+++...#', '#.......#', '#########', '...###...', '..#####..'],
  holding: ['#########', '.#.....#.', '.#.+++.#.', '..#.+.#..', '...#+#...', '..#...#..', '.#..+..#.', '.#.+++.#.', '#########'],
  waiting: ['.#######.', '####.####', '####.####', '####.####', '#########', '####.####', '.#######.', '..##.....', '..#......'],
  done: ['.........', '.......##', '......###', '##...###.', '###.###..', '.#####...', '..###....', '...#.....', '.........'],
  idle: ['.........', '.##...##.', '.##...##.', '.##...##.', '.##...##.', '.##...##.', '.##...##.', '.##...##.', '.........'],
  asleep: ['....#####', '.......#.', '......#..', '.....#...', '....#####', '####.....', '..#......', '.#.......', '####.....'],
  open: ['#########', '#########', '#.......#', '#.......#', '#.......#', '#.......#', '#.......#', '#.......#', '#########'],
};

const $ = (id) => document.getElementById(id);
const cells = Array.from({ length: GPU_CELLS }, () => document.createElement('i'));
const rows = new Map(), sections = new Map(), arrival = new Map();
let view = {}, shown = null, reading = null, order = [], waitingBefore = null, arrivals = 0, audio = null;

$('cells').append(...cells);
for (const [name, color] of Object.entries(STATUS)) document.documentElement.style.setProperty(`--${name}`, color);

function icon(name) {
  const ns = 'http://www.w3.org/2000/svg', bitmap = ICONS[name], svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', `0 0 ${bitmap[0].length} ${bitmap.length}`);
  svg.setAttribute('aria-hidden', 'true');
  for (const [mark, cls] of [['#', 'solid'], ['+', 'blink']]) {
    const path = document.createElementNS(ns, 'path');
    path.setAttribute('d', bitmap.flatMap((line, y) => [...line].map((c, x) => (c === mark ? `M${x} ${y}h1v1h-1z` : ''))).join(''));
    path.setAttribute('class', cls);
    svg.append(path);
  }
  return svg;
}

const needsYou = (w) => w.state === 'waiting' && !isStale(w);
const needText = (n) => `${n} need${n === 1 ? 's' : ''} you`;

function departmentOf(w) {
  const found = roomOf(w);
  if (!found) throw new Error(`No department takes workers of kind "${w.kind}"`);
  return found;
}

function groupStaff(workers, now) {
  for (const w of workers) if (!arrival.has(w.id)) arrival.set(w.id, arrivals++);
  const byId = new Map(workers.map((w) => [w.id, w]));
  for (const id of arrival.keys()) if (!byId.has(id)) arrival.delete(id);
  const inOrder = [...workers].sort((a, b) => arrival.get(a.id) - arrival.get(b.id));
  const groups = Object.fromEntries(Object.keys(DEPARTMENTS).map((id) => [id, []]));
  const leads = inOrder.filter((w) => !byId.has(bossOf(w)));
  const tired = (w) => lookOf(w, now) === 'asleep';
  for (const w of [...leads.filter((x) => !tired(x)), ...leads.filter(tired)]) groups[departmentOf(w)].push({ lead: w, team: under(inOrder, w.id) });
  return groups;
}

function rowFor(w, now, last) {
  let r = rows.get(w.id);
  if (!r) {
    const name = make('b'), status = make('span'), mail = make('small'), button = make('button', 'row', name, status, mail);
    button.dataset.id = w.id;
    button.addEventListener('click', () => view.onSelect(w.id));
    rows.set(w.id, (r = { item: make('li', '', button), button, name, status, mail }));
  }
  const look = lookOf(w, now);
  if (r.button.dataset.look !== look) {
    r.button.querySelector('svg')?.remove();
    r.button.prepend(icon(look));
    r.button.dataset.look = look;
  }
  r.item.style.setProperty('--team', teamColour(topLead(view.workers, w).id)?.[2] ?? 'transparent');
  put(r.name, w.name);
  put(r.status, `${statusText(w, now)}${w.windows ? `, ${w.windows.length} windows` : ''}`);
  const letter = view.mailFor?.(w.id), jobs = jobsOf(w.id);
  put(r.mail, letter?.words ?? (jobs ? jobWords(jobs) : draftFor(w.id) ? 'Draft' : ''));
  r.mail.className = letter?.answer ? 'answer' : letter?.bad ? 'bad' : !letter && jobs ? 'job' : '';
  r.button.setAttribute('aria-pressed', String(w.id === view.selected));
  r.item.className = `${last === undefined ? '' : last ? 'sub last' : 'sub'}${view.workers.some((x) => x.id === w.parent && x.parent) ? ' deep' : ''}${isStale(w) ? ' gone-quiet' : ''}`;
  return r.item;
}

/** What stands beside an agent whose chudlings have finished something for it. */
export const jobWords = (n) => `${n} job${n === 1 ? '' : 's'} done`;

// So many chudlings of one lead are listed. More are one line that unfolds, or a few busy leads would hide everybody else.
const MOST_LISTED = 3;
const unfolded = new Set(), folds = new Map();

function foldFor(lead, team, open) {
  let f = folds.get(lead.id);
  if (!f) {
    const words = make('span'), button = make('button', 'row fold', words);
    button.addEventListener('click', () => { if (!unfolded.delete(lead.id)) unfolded.add(lead.id); view.redraw(); });
    folds.set(lead.id, (f = { item: make('li', 'sub', button), button, words }));
  }
  const busy = team.filter((w) => w.state === 'working' && !isStale(w)).length;
  put(f.words, open ? 'Show fewer' : `${team.length} chudlings${busy ? `, ${busy} working` : ''}`);
  f.button.setAttribute('aria-expanded', String(open));
  f.item.style.setProperty('--team', teamColour(topLead(view.workers, lead).id)?.[2] ?? 'transparent');
  f.item.className = open ? 'sub' : 'sub last';
  return f.item;
}

function teamRows(lead, team, now) {
  const rowsOf = (some, ends) => some.map((w) => rowFor(w, now, ends && w === some.at(-1)));
  if (team.length <= MOST_LISTED) return rowsOf(team, true);
  const open = unfolded.has(lead.id), all = rowsOf(team, true);
  // Whoever needs you, or is being read, is never folded away.
  const wanted = open ? team : team.filter((w) => needsYou(w) || w.id === view.selected);
  if (!open) for (const w of wanted) rowFor(w, now, false);
  const fold = foldFor(lead, team, open), listed = wanted.map((w) => all[team.indexOf(w)]);
  return open ? [fold, ...listed] : [...listed, fold];
}

function paint(node, id) { DEPARTMENTS[id].accent.forEach((color, i) => node.style.setProperty(`--a${i}`, color)); }

function sectionFor(id, pods, now, unread) {
  let s = sections.get(id);
  if (!s) {
    const count = make('small'), sign = make('button', 'sign', DEPARTMENTS[id].name, count);
    sign.title = 'Show this room';
    sign.addEventListener('click', () => view.onFrameRoom(id));
    const list = make('ul');
    s = { node: make('section', '', make('h2', '', sign), list), count, list, empty: make('li', 'empty', 'Nobody here') };
    paint(s.node, id);
    sections.set(id, s);
  }
  put(s.empty, unread ? "Can't see this room right now" : 'Nobody here');
  const people = pods.flatMap(({ lead, team }) => [lead, ...team]), seen = people.filter((w) => !isStale(w));
  const need = seen.filter(needsYou).length, busy = seen.filter((w) => w.state === 'working').length;
  put(s.count, need ? `${needText(need)}, ${people.length} here` : busy ? `${busy} working, ${people.length} here` : people.length ? `${people.length} here` : '');
  const items = pods.flatMap(({ lead, team }) => [rowFor(lead, now), ...teamRows(lead, team, now)]);
  place(s.list, items.length ? items : [s.empty]);
  return s.node;
}

const facts = { list: make('dl'), rows: new Map() };

export function portrait(w) {
  const c = document.createElement('canvas');
  c.width = CHAR_W;
  c.height = CHAR_H;
  if (w.parent) {
    const little = chudlingPicture(w.id, dressed(topLead(view.workers, w).id).accent, view.workers.some((x) => x.id === w.parent && x.parent), { hat: w.doing });
    c.getContext('2d').drawImage(little, (CHAR_W - little.width) / 2, CHAR_FOOT - little.height);
    return c;
  }
  drawCharacter(c.getContext('2d'), { kind: w.kind, look: dressed(w.id), dir: 's', pose: 'stand', frame: 0 }, CHAR_W / 2, CHAR_FOOT);
  return c;
}

function close() {
  const id = view.selected;
  view.onSelect(null);
  (view.home() ?? rows.get(id)?.button)?.focus({ preventScroll: true });
}

function fact(key, value, onClick) {
  let f = facts.rows.get(key);
  if (!f) {
    const target = onClick ? make('button') : make('dd');
    f = { target, nodes: [make('dt', '', key), onClick ? make('dd', '', target) : target] };
    facts.rows.set(key, f);
  }
  f.target.onclick = onClick ?? null;
  put(f.target, String(value));
  return f.nodes;
}

const LONG_NAME = 40;

function updateFacts(w, workers, now) {
  const lead = workers.find((x) => x.id === w.parent), team = workers.filter((x) => x.parent === w.id);
  const department = departmentOf(topLead(workers, w)), { started, reports_to, last_active, ...rest } = w.detail;
  paint($('brain'), department);
  // The heading cuts a long name on a phone.
  const nodes = w.name.length > LONG_NAME ? fact('Name', w.name) : [];
  nodes.push(...fact('Room', DEPARTMENTS[department].name, () => view.onFrameRoom(department)));
  if (lead) nodes.push(...fact('Reports to', lead.name, () => view.onSelect(lead.id)));
  else if (reports_to) nodes.push(...fact('Reported to', reports_to));
  if (team.length) nodes.push(...fact('Subagents', `${team.length}, ${team.filter((x) => x.state === 'working').length} working`));
  for (const [key, value] of Object.entries(rest)) nodes.push(...fact(LABELS[key] ?? (key[0].toUpperCase() + key.slice(1)).replaceAll('_', ' '), value));
  if (started) nodes.push(...fact('Started', `${ago(started, now)} ago`));
  if (last_active) nodes.push(...fact('Last active', `${ago(last_active, now)} ago`));
  else if (w.since && w.since !== started) nodes.push(...fact('Last change', `${ago(w.since, now)} ago`));
  place(facts.list, nodes);
}

// Someone who leaves while you read stays open until you close them.
function updateReading(id, workers, now) {
  const w = workers.find((x) => x.id === id), others = workers.filter((x) => needsYou(x) && x.id !== id).length;
  if (id && w) reading = w;
  if (id !== shown) facts.rows.clear();
  if (w) updateFacts(w, workers, now);
  if (!id && shown) closeBrain();
  if (id && id !== shown && w) openBrain(w, statusText(w, now), { portrait, facts: facts.list, go, onClose: close, others, workers, memorizer: view.memorizer });
  else if (id && reading?.id === id) updateBrain(reading, statusText(reading, now), others, workers);
  shown = id;
}

// Previous and Next keep the order they had when the brain was opened. Newcomers go at the end.
function keepOrder(id, workers) {
  const listed = listButtons().map((b) => b.dataset.id).filter(Boolean), here = new Set(workers.map((w) => w.id));
  order = id && shown ? [...order.filter((x) => here.has(x) || x === id), ...listed.filter((x) => !order.includes(x))] : listed;
}

function go(step) {
  const ids = step ? order : order.filter((id) => rows.get(id)?.button.dataset.look === 'waiting' && !rows.get(id).item.classList.contains('gone-quiet')), at = ids.indexOf(view.selected);
  if (ids.length) view.onSelect(ids[at < 0 ? (step < 0 ? ids.length - 1 : 0) : (at + (step || 1) + ids.length) % ids.length]);
}

function updateHeader(state, offline) {
  const workers = state.workers, need = workers.filter(needsYou).length, calls = need + (state.mail?.asks?.length ?? 0);
  $('need').hidden = !need || offline;
  put($('need').firstChild, needText(need));
  put($('need').lastChild, workers.filter(needsYou).map((w) => w.name).join(', '));
  put($('busy'), offline ? '' : `${workers.filter((w) => w.state === 'working' && !isStale(w)).length} working`);
  put($('total'), offline ? 'Office closed' : `${workers.length} staff`);
  document.title = offline ? 'Bullpen, closed' : calls ? `(${calls}) Bullpen` : 'Bullpen';
  const gpu = state.gpu;
  $('gpu').hidden = offline || !(gpu || state.gpu_silent);
  $('cells').hidden = !gpu;
  put($('gpu-use'), gpuWords(state)[0]);
  put($('gpu-memory'), gpuWords(state)[1]);
  if (!gpu) return;
  cells.forEach((c, i) => c.classList.toggle('lit', i < Math.round((gpu.util / 100) * GPU_CELLS)));
}

function updateProblem(state, offline) {
  const errors = offline || !state ? [] : Object.entries(state.errors), lines = errors.map(([source, message]) => `${source}: ${message}`), more = errors.length - 1;
  if (offline && state) lines.push(`This is how it looked at ${new Date(state.at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}.`);
  $('problem').hidden = !(offline || errors.length);
  if ($('problem').hidden) return;
  const line = $('problem').firstChild;
  put(line.firstChild, offline ? view.trouble : `Can't read ${errors[0][0]}${more ? `, and ${more} more` : ' right now'}`);
  put(line.lastChild, lines.join('\n'));
}

function announce(workers, asked) {
  const waiting = workers.filter(needsYou), fresh = waitingBefore && waiting.filter((w) => !waitingBefore.has(w.id));
  waitingBefore = new Set(waiting.map((w) => w.id));
  if (!waiting.length && !asked) put($('news'), '');
  if (asked && !fresh?.length) put($('news'), 'You decide whether agents may write to each other for longer');
  if (asked && audio) chime();
  if (!fresh?.length) return;
  put($('news'), fresh.length === 1 ? `${fresh[0].name} needs you` : `${fresh.length} more need you`);
  if (audio && !asked) chime();
}

/** A small creature going into a machine. Silent while the sound is off. */
export function screech() {
  if (!audio) return;
  const at = audio.currentTime, volume = audio.createGain();
  volume.gain.setValueAtTime(0.0001, at);
  volume.gain.exponentialRampToValueAtTime(0.09, at + 0.04);
  volume.gain.setValueAtTime(0.09, at + 0.7);
  volume.gain.exponentialRampToValueAtTime(0.0001, at + 1.2);
  volume.connect(audio.destination);
  for (const [type, k] of [['sawtooth', 1], ['square', 1.5]]) {
    const voice = audio.createOscillator(), wobble = audio.createOscillator(), depth = audio.createGain();
    voice.type = type;
    voice.frequency.setValueAtTime(620 * k, at);
    voice.frequency.exponentialRampToValueAtTime(1500 * k, at + 0.25);
    voice.frequency.exponentialRampToValueAtTime(380 * k, at + 1.2);
    wobble.frequency.value = 31;
    depth.gain.value = 110 * k;
    wobble.connect(depth).connect(voice.frequency);
    voice.connect(volume);
    for (const o of [voice, wobble]) { o.start(at); o.stop(at + 1.25); }
  }
}

function chime() {
  [[660, 0], [880, 0.12]].forEach(([pitch, delay]) => {
    const tone = audio.createOscillator(), volume = audio.createGain(), at = audio.currentTime + delay;
    tone.type = 'square';
    tone.frequency.value = pitch;
    volume.gain.setValueAtTime(0.05, at);
    volume.gain.setValueAtTime(0, at + 0.1);
    tone.connect(volume).connect(audio.destination);
    tone.start(at);
    tone.stop(at + 0.11);
  });
}

$('sound').addEventListener('click', () => {
  if (audio) { audio.close(); audio = null; } else { audio = new AudioContext(); chime(); }
  $('sound').setAttribute('aria-pressed', String(Boolean(audio)));
  put($('sound').querySelector('span'), audio ? 'Sound on' : 'Sound off');
});

const listButtons = () => [...$('list').querySelectorAll('button')];

$('need').addEventListener('click', () => {
  go(0);
});

$('list').addEventListener('keydown', (e) => {
  const buttons = listButtons(), at = buttons.indexOf(document.activeElement);
  const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: buttons.length - 1 }[e.key];
  if (to === undefined || at < 0 || e.ctrlKey || e.altKey || e.metaKey) return;
  e.preventDefault();
  buttons[Math.max(0, Math.min(buttons.length - 1, to))].focus();
});

document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && view.selected) close(); });

export function updatePanel(state, options) {
  view = { ...options, workers: state?.workers ?? [] };
  const offline = Boolean(options.offline);
  updateProblem(state, offline);
  $('list').classList.toggle('stale', offline);
  if (!state) { put($('total'), offline ? 'Office closed' : 'Opening the office'); return; }

  const focused = document.activeElement, index = listButtons().indexOf(focused);
  const now = offline ? state.at : Date.now();
  updateHeader(state, offline);
  const groups = groupStaff(state.workers, now);
  listMemories($('memories').lastElementChild, state.memories);
  put($('filed'), offline ? '' : view.memorizer.plate(performance.now()));
  listUsage($('usage').lastElementChild.lastElementChild, state.usage);
  place($('list'), Object.keys(groups).filter((id) => id === 'claude' || groups[id].length).map((id) => sectionFor(id, groups[id], now, (state.unread ?? []).some((source) => SOURCE_ROOM[source] === id))));
  for (const known of [rows, folds, unfolded]) for (const id of known.keys()) if (!arrival.has(id)) known.delete(id);
  keepOrder(options.selected ?? null, state.workers);
  updateReading(options.selected ?? null, state.workers, now);
  const asked = view.mailAsks?.sync(state.mail, offline) ?? 0;
  if (!offline) announce(state.workers, asked);

  if (index < 0 || shown || document.activeElement === focused) return;
  const buttons = listButtons();
  (focused.isConnected ? focused : buttons[Math.min(index, buttons.length - 1)]).focus({ preventScroll: true });
}
