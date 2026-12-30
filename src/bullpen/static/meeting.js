// Meetings: agents walk to the table, get the user's topic, answer it, and react to each other.
// Nothing is sent except by a press of "Start the meeting" in here, below the line that says whom it interrupts.
// Whoever was dragged to the table is only picked. What agents say is text by a model and is shown as text.
import { alertLine, closeTitled, connect, dock, el, key, place, post, refresh, say, visible } from './manager.js';
import { make } from './dom.js';
import { hang } from './strips.js';
import { pieces } from './prose.js';
import { topLead } from './family.js';
import { drawBubble } from './effects.js';
import { SPOT, drawRug, drawSpeech, drawTable, drawThinking, gist, placeAt } from './meeting-art.js';

const ASK_MS = 30_000, PLAN_MS = 4000;
const FEWEST = 2, MOST = 5, MAX_TOPIC = 300;
const SPEECH_S = 5;
// A picture of the office that was taken before the last press must not bring an older meeting back.
const DIRECT_MS = 2500;
const TITLE = 'Meeting';
const ACTIVE = ['gathering', 'asking', 'summing'];
const SITS = /^(claude|codex|opencode):/;
const STATES = { working: 'working, so it is left alone', waiting: 'needs you first', open: 'not clear whether it is free' };
const PARTS = [['agree', 'What they agree on'], ['disagree', 'Where they differ'], ['decide', 'For you to decide']];
const KINDS = { claude: 'Claude Code', codex: 'Codex', opencode: 'OpenCode' };

const CSS = `
.who li + li { margin-top: 6px; }
.who label { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 0 10px; align-items: center; min-height: 44px; margin: 0; padding: 6px 10px 8px; background: var(--lift); border-left: 4px solid var(--edge); cursor: pointer; overflow-wrap: anywhere; }
.who label:has(:checked) { background: #1f2d4a; border-color: #7ba7d0; }
.who label:has(:disabled) { background: none; color: var(--soft); cursor: default; }
.who input, .rounds input { width: 20px; height: 20px; margin: 0; accent-color: #7ba7d0; }
.who span { grid-column: 2; }
.rounds { margin: 0; padding: 0; border: 0; }
.rounds legend { margin-bottom: 6px; padding: 0; }
.rounds label { display: flex; gap: 10px; align-items: center; min-height: 40px; margin: 0; cursor: pointer; }
.topic { min-height: 84px; }
.line { padding-left: 10px; border-left: 4px solid var(--waiting); overflow-wrap: anywhere; }
.points { padding: 0 0 0 18px; list-style: square; }
.points li { overflow-wrap: anywhere; }
.points li + li { margin-top: 4px; }
.part { padding: 8px 12px 10px; background: var(--lift); border-left: 6px solid var(--edge); }
.part.decide { border-color: var(--waiting); }
.part h3 { margin-bottom: 4px; }
footer .key { width: 100%; text-align: center; }
footer .row .key { width: auto; flex: 1; }
`;

const kept = { picked: [], topic: '', rounds: 1, meeting: null, told: -Infinity, fresh: false, read: '', workers: [] };
let sheet = null, panelNow = null, redraw = () => {};

export const isOn = (m) => Boolean(m) && ACTIVE.includes(m.stage);
export const inMeeting = (id, m = kept.meeting) => isOn(m) && m.people.some((p) => p.id === id && p.here);

// Words ------------------------------------------------------------------------

export function stageWords(m) {
  const asked = m.people.filter((p) => p.asked || p.said.some((s) => s.round === m.round)), here = m.people.filter((p) => p.here);
  const back = here.filter((p) => p.said.some((s) => s.round === m.round)).length, count = `${back} of ${Math.max(here.length, back)} in`;
  switch (m.stage) {
    case 'gathering': return m.starts_in ? `Starts in ${m.starts_in} ${m.starts_in === 1 ? 'second' : 'seconds'}` : 'Taking their places';
    case 'asking': return !asked.length ? 'Taking their places' : m.round ? `Reaction ${m.round} of ${m.rounds}: ${count}` : `First answers: ${count}`;
    case 'summing': return 'The manager is summing it up';
    case 'done': return 'The meeting is over';
    case 'stopped': return 'You stopped the meeting';
    case 'failed': return 'The meeting ended early';
    default: throw new Error(`Unknown stage of a meeting: ${m.stage}`);
  }
}

/** Who has to be answered before the meeting can go on, by name. */
export const needsYou = (m, workers) => (m.stage === 'asking' ? m.people.filter((p) => p.here && workers.some((w) => w.id === p.id && isAsking(w))).map((p) => p.name) : []);

const listed = (names) => (names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names.at(-1)}` : names[0]);

function nowWords(m) {
  const names = needsYou(m, kept.workers);
  return names.length ? `${listed(names)} ${names.length > 1 ? 'need' : 'needs'} you first` : stageWords(m);
}

export function personWords(p, m) {
  if (!p.here) return { tone: 'warn', words: p.note };
  if (p.asked) return { tone: '', words: p.note || (isOn(m) ? 'Thinking' : 'Did not answer') };
  if (m.stage === 'gathering') return { tone: '', words: 'Not asked yet' };
  if (p.note) return { tone: '', words: p.note };
  return p.said.length ? { tone: 'good', words: `Said ${p.said.length === 1 ? 'one thing' : `${p.said.length} things`}` } : { tone: '', words: isOn(m) ? 'Not asked yet' : 'Was not asked' };
}

/** Whose words hang over the table at `now`, in ms: the newest first, then all of that round in turn. */
export function speaker(m, now) {
  const all = m.people.flatMap((p, i) => p.said.map((s) => ({ ...s, i, id: p.id }))).sort((a, b) => a.at - b.at);
  if (!all.length) return null;
  const newest = all.at(-1), round = all.filter((s) => s.round === newest.round), since = (now - newest.at) / 1000;
  return since < SPEECH_S ? newest : round[Math.floor(since / SPEECH_S - 1) % round.length];
}

const sessions = (workers) => workers.filter((w) => !w.parent && SITS.test(w.id));
const isAsking = (w) => w.state === 'waiting' && w.stale === undefined;
const isFree = (w) => w.state === 'idle' && w.stale === undefined;

// In the office ----------------------------------------------------------------

// hall(): plan.hall. workers(): who is in the office. redraw(): something changed while the office stood still.
export class MeetingSpot {
  constructor({ hall, workers, token, open, redraw: again }) {
    Object.assign(this, { hall, workers, open });
    this.asked = new Set();
    redraw = () => { this.strip?.draw(kept.meeting); again(); };
    this.strip = new Strip(open, token);
  }

  get at() { const { council, yard } = this.hall(); return { x: council.x - 150, y: yard.y + 100 }; }

  // meeting is what the office reports. The answer to a press in the panel is newer than that for a moment.
  sync(meeting) {
    kept.workers = this.workers();
    if (performance.now() - kept.told > DIRECT_MS) adopt(meeting);
    const m = kept.meeting, now = new Set(isOn(m) ? m.people.filter((p) => p.asked).map((p) => `${m.id}|${m.round}|${p.id}`) : []);
    const fresh = [...now].filter((k) => !this.asked.has(k)).map((k) => k.split('|')[2]);
    if (fresh.length && this.synced) dispatchEvent(new CustomEvent('bullpen-message', { detail: { ids: fresh } }));
    this.asked = now;
    this.synced = true;
    this.strip.draw(m);
  }

  // Who stands at the table: those in the meeting, or those picked for one while the panel is open.
  get people() {
    if (isOn(kept.meeting)) return kept.meeting.people.map((p) => (p.here ? p.id : null));
    if (!panelNow?.host.isConnected) return [];
    const free = new Set(this.workers().filter(isFree).map((w) => w.id));
    return kept.picked.filter((id) => free.has(id));
  }

  place(id) {
    const people = this.people, i = people.indexOf(id);
    return i < 0 || i >= MOST ? null : placeAt(this.at, i, Math.min(MOST, people.length));
  }

  /** What subagents keep off, or null. */
  get floor() { return this.people.length ? { ...this.at, rx: SPOT.w / 2 + 4, ry: SPOT.h / 2 + 8 } : null; }

  hit(x, y) {
    const { at } = this;
    return ((x - at.x) / (SPOT.w / 2)) ** 2 + ((y - at.y) / (SPOT.h / 2)) ** 2 < 1 ? 'meeting' : null;
  }

  drawFloor(g, lit) { drawRug(g, this.at, lit); }
  drawTable(g) { drawTable(g, this.at); }

  // head(id) is the {x, y} above somebody, or null while they are on their way.
  drawWaiting(g, head, t) {
    const { waiting } = this;
    for (const id of waiting) {
      const at = head(id);
      if (at) drawBubble(g, 'waiting', at.x, at.y, t);
    }
    if (kept.meeting?.stage !== 'asking') return;
    for (const p of kept.meeting.people) {
      const at = p.here && p.asked && !waiting.includes(p.id) && head(p.id);
      if (at) drawThinking(g, at.x, at.y, t);
    }
  }

  // Those at the table who need the user.
  get waiting() {
    const { people } = this;
    return people.length ? this.workers().filter((w) => isAsking(w) && people.includes(w.id)).map((w) => w.id) : people;
  }

  // While somebody needs the user, nothing is said over the table, because it could cover the mark.
  // toScreen turns art pixels into screen pixels, pen has size(n) and measure(words), s is the scale of the office.
  /** Returns the box of what is said, if somebody speaks. */
  speak(out, { pen, head, toScreen, s, size, bounds }) {
    if (!isOn(kept.meeting) || this.waiting.length) return null;
    const said = speaker(kept.meeting, Date.now()), at = said && head(said.id);
    if (!at) return null;
    pen.size(size);
    const { x, y } = toScreen({ x: at.x, y: at.y - 2 }), side = Math.abs(at.x - this.at.x) > 25 ? Math.sign(at.x - this.at.x) : 0;
    return drawSpeech(out, visible(gist(said.text)), { x, y, side, size, edge: Math.max(1, Math.round(s)), width: Math.min(bounds.w * 0.8, Math.max(size * 11, 120 * s)), measure: pen.measure, bounds });
  }
}

// A line over the office while there is a meeting, with the way to stop it.
class Strip {
  constructor(open, token) {
    this.words = make('span', '');
    this.words.setAttribute('role', 'status');
    this.show = make('button', 'key', 'Open');
    this.stop = make('button', 'key', 'Stop');
    this.node = make('div', '', this.words, this.show, this.stop);
    this.node.id = 'meeting-strip';
    this.node.hidden = true;
    this.show.addEventListener('click', () => open());
    this.stop.addEventListener('click', () => stopMeeting().catch((e) => { this.words.textContent = visible(e.message); }));
    this.may = false;
    token.then((t) => { this.may = Boolean(t); if (t) connect({ token: t }); redraw(); }, () => { this.may = false; });
    hang(this.node, () => document.querySelector('main'));
  }

  draw(m) {
    const on = isOn(m), news = m && !on && kept.read !== m.id, open = Boolean(panelNow?.host.isConnected);
    this.node.hidden = open || !(on || (news && this.seen === m.id));
    if (on) this.seen = m.id;
    if (this.node.hidden) return;
    const who = listed(m.people.map((p) => p.name)), words = on ? nowWords(m) : stageWords(m);
    say(this.words, on && words === stageWords(m) ? `${words}. ${who}` : words);
    this.words.title = `${who}\n${m.topic}`;
    this.show.textContent = on ? 'Open' : 'Read it';
    this.show.hidden = !this.may;
    this.stop.hidden = !(on && this.may);
  }
}

function adopt(meeting) {
  kept.meeting = meeting ?? null;
  if (isOn(kept.meeting)) { kept.fresh = false; kept.picked = []; }
}

function take(meeting) {
  adopt(meeting);
  kept.told = performance.now();
  redraw();
}

async function stopMeeting() { take((await post('meeting/stop', {}, ASK_MS)).meeting); }

// The panel --------------------------------------------------------------------

export const closeMeeting = () => closeTitled(TITLE);

// worker is one that was dropped on the table, if any. The panel that is open already stays, with what was typed.
export function openMeeting({ token, worker = null, workers = [] }) {
  connect({ token });
  const words = worker ? pick(worker, workers) : '';
  if (!panelNow?.host.isConnected) {
    panelNow = dock(TITLE, 'Two to five idle agents talk something over');
    if (!sheet) { sheet = new CSSStyleSheet(); sheet.replaceSync(CSS); }
    panelNow.root.adoptedStyleSheets = [...panelNow.root.adoptedStyleSheets, sheet];
    build(panelNow);
    const { host } = panelNow, gone = new MutationObserver(() => { if (!host.isConnected) { gone.disconnect(); redraw(); } });
    gone.observe(host.parentNode, { childList: true });
    redraw();
  }
  if (worker && !isOn(kept.meeting)) kept.fresh = true;
  say(panelNow.dropped, words);
  panelNow.dropped.hidden = !words;
  panelNow.planned = 0;
  panelNow.draw();
  refresh(panelNow);
  return panelNow;
}

// Returns what the user should know about the one they brought.
function pick(worker, workers) {
  if (isOn(kept.meeting)) return `There is a meeting already, so ${worker.name} was not added.`;
  if (worker.parent === 'manager') return `${worker.name} is a helper you released, so it cannot take part. Write to it in its own chat.`;
  const lead = topLead(workers, worker), who = worker.parent ? `${worker.name} is a subagent. Its lead, ${lead.name}, ` : `${worker.name} `;
  if (!SITS.test(lead.id)) return `${who}cannot take part. Only Claude Code, Codex and OpenCode sessions can.`;
  if (kept.picked.includes(lead.id)) return worker.parent ? `${who}is at the table already.` : '';
  if (!isFree(lead)) return `${who}does not take part: ${STATES[lead.state] ?? STATES.open}.`;
  if (kept.picked.length >= MOST) return `The table has room for ${MOST}. Take somebody out first.`;
  kept.picked.push(lead.id);
  return worker.parent ? `${who}takes part instead.` : '';
}

function build(panel) {
  panel.rows = new Map();
  panel.dropped = el('p', { className: 'problem', hidden: true });
  panel.dropped.setAttribute('role', 'status');
  panel.whoTitle = el('h3', { textContent: 'Who' });
  panel.who = el('ul', { className: 'who' });
  panel.nobody = el('p', { className: 'soft', textContent: 'Looking who is here' });
  panel.topic = el('textarea', { id: 'topic', className: 'topic', rows: 3, maxLength: MAX_TOPIC, value: kept.topic, placeholder: 'Should the page load the pictures first or the text?' });
  panel.topic.addEventListener('input', () => { kept.topic = panel.topic.value; kept.fresh = true; say(panel.problem, ''); panel.draw(); });
  const round = (n, words) => {
    const input = el('input', { type: 'radio', name: 'rounds', checked: kept.rounds === n });
    input.addEventListener('change', () => { kept.rounds = n; replan(panel); });
    return el('label', {}, input, el('span', { textContent: words }));
  };
  panel.long = key('Let local AIs and others talk in turns', () => { closeMeeting(); dispatchEvent(new CustomEvent('bullpen-locals', { detail: { table: true } })); });
  panel.ask = el('div', {}, el('label', { htmlFor: 'topic', textContent: 'What should they talk about?' }), panel.topic);
  panel.form = el('div', { className: 'stack' },
    el('fieldset', { className: 'rounds' }, el('legend', { textContent: 'After the first answers, they react to each other' }), round(1, 'Once'), round(2, 'Twice')),
    el('p', { className: 'soft', textContent: 'Each sees what the others wrote, marked as theirs and shortened to fit. Every message tells them only to answer and to change no files. What looks like a password or key is taken out, but Bullpen cannot catch every one.' }));

  panel.line = el('p', { className: 'line' });
  panel.line.id = 'line';
  panel.line.setAttribute('role', 'status');
  panel.problem = alertLine();
  panel.go = key('Start the meeting', () => start(panel), 'key main');
  panel.go.setAttribute('aria-describedby', 'line');
  panel.stop = key('Stop the meeting', () => act(panel, stopMeeting));
  panel.fresh = key('Hold another meeting', () => { kept.picked = []; kept.topic = panel.topic.value = ''; replan(panel); panel.name.focus({ preventScroll: true }); });
  panel.retry = key('Try the summary again', () => act(panel, async () => take((await post('meeting/again', {}, ASK_MS)).meeting)), 'key main');
  panel.cost = el('p', { className: 'line', textContent: 'Trying again uses one more short Claude call on your plan. It asks none of them again.' });
  panel.cost.id = 'cost';
  panel.retry.setAttribute('aria-describedby', 'cost');
  panel.foot.append(panel.problem, panel.line, panel.go, panel.stop, panel.cost, panel.retry, panel.fresh);

  panel.about = el('div', {}, el('p', { className: 'soft', textContent: 'You asked them' }), el('p', { className: 'words' }));
  panel.outcome = el('div', { className: 'stack' });
  panel.failure = el('p', { className: 'problem' });
  panel.saidTitle = el('h3', { textContent: 'What they said' });
  panel.people = el('div');
  panel.left = el('p', { className: 'soft' });

  panel.load = async () => {
    if (drafting()) {
      const response = await fetch('/api/state', { signal: AbortSignal.timeout(ASK_MS) });
      if (!response.ok) throw new Error(`The office could not be read (error ${response.status}).`);
      const { workers, meeting } = await response.json();
      if (isOn(meeting) && performance.now() - kept.told > DIRECT_MS) take(meeting);
      panel.sessions = sessions(workers);
      if (panel.sessions.length) kept.picked = kept.picked.filter((id) => panel.sessions.some((w) => w.id === id));
      await plan(panel);
    } else {
      take((await post('meeting/status', {}, ASK_MS)).meeting);
    }
  };
  panel.draw = () => {
    const hadFocus = document.activeElement === panel.host;
    draw(panel);
    if (hadFocus && document.activeElement !== panel.host) panel.name.focus({ preventScroll: true });
  };
  panel.pending = () => drafting() || isOn(kept.meeting);
}

const drafting = () => !isOn(kept.meeting) && (kept.fresh || !kept.meeting);
const wishOf = () => JSON.stringify([kept.picked, kept.rounds]);

// Who can take part changes all the time, and the line promises names. So it is asked again while the panel is open.
async function plan(panel) {
  const wish = wishOf();
  if (!kept.picked.length) { panel.plan = null; return; }
  if (panel.plan?.wish === wish && performance.now() - panel.planned < PLAN_MS) return;
  const found = await post('meeting/plan', { ids: kept.picked, rounds: kept.rounds, topic: kept.topic }, ASK_MS);
  panel.planned = performance.now();
  panel.plan = { ...found, wish };
}

function replan(panel) {
  kept.fresh = true;
  say(panel.problem, '');
  panel.draw();
  redraw();
  refresh(panel);
}

function draw(panel) {
  const m = kept.meeting, draft = drafting(), on = isOn(m);
  panel.go.hidden = panel.line.hidden = !draft;
  panel.stop.hidden = !on;
  panel.fresh.hidden = draft || on;
  panel.cost.hidden = panel.retry.hidden = draft || on || !m.again;
  if (draft) { drawDraft(panel); return; }
  if (!on) kept.read = m.id;
  drawMeeting(panel, m);
}

function drawDraft(panel) {
  say(panel.now, 'Two to five idle agents talk something over');
  const people = panel.sessions ?? [], full = kept.picked.length >= MOST;
  // Those who are free come first, in the order of the office, so that a row does not jump when it is ticked.
  const rows = [...people].sort((a, b) => isFree(b) - isFree(a)).map((w) => {
    const picked = kept.picked.includes(w.id), row = panel.rows.get(w.id) ?? newRow(panel, w);
    row.box.checked = picked;
    row.box.disabled = !picked && (full || !isFree(w));
    say(row.name, w.name);
    say(row.words, `${KINDS[w.kind] ?? w.kind}, ${isFree(w) ? 'idle' : STATES[w.state] ?? STATES.open}`);
    return row.node;
  });
  place(panel.who, rows);
  say(panel.nobody, panel.sessions ? 'No Claude Code, Codex or OpenCode session is open.' : 'Looking who is here');
  place(panel.body, [...(panel.dropped.hidden ? [] : [panel.dropped]), panel.ask, panel.whoTitle, rows.length ? panel.who : panel.nobody, panel.form, panel.long]);
  const found = panel.plan?.wish === wishOf() ? panel.plan : null;
  say(panel.line, !kept.picked.length ? 'Tick at least two, or drag them to the table.' : found ? found.line : 'Checking who can take part');
  panel.ready = Boolean(found?.can && kept.topic.trim() && !panel.acting);
  panel.go.setAttribute('aria-disabled', String(!panel.ready));
  say(panel.go, panel.acting ? 'Calling them' : found?.can && !kept.topic.trim() ? 'Type a topic to start' : 'Start the meeting');
}

function newRow(panel, w) {
  const row = { box: el('input', { type: 'checkbox' }), name: el('b'), words: el('span', { className: 'soft' }) };
  row.box.addEventListener('change', () => {
    kept.picked = row.box.checked ? [...kept.picked, w.id] : kept.picked.filter((id) => id !== w.id);
    panel.dropped.hidden = true;
    replan(panel);
  });
  row.node = el('li', {}, el('label', {}, row.box, row.name, row.words));
  panel.rows.set(w.id, row);
  return row;
}

async function start(panel) {
  if (!panel.ready) return;
  const { here } = panel.plan;
  await act(panel, async () => take((await post('meeting/start', { ids: kept.picked, seen: here.map((p) => p.id), topic: kept.topic, rounds: kept.rounds }, ASK_MS)).meeting));
}

async function act(panel, job) {
  if (panel.acting) return;
  panel.acting = true;
  say(panel.problem, '');
  panel.draw();
  try { await job(); } catch (e) { say(panel.problem, e.nothingSent ? e.message : `${e.message} It may have gone through. Look below before you try again.`); }
  panel.acting = false;
  panel.planned = 0;
  if (!panel.host.isConnected) return;
  panel.draw();
  refresh(panel);
}

function drawMeeting(panel, m) {
  say(panel.now, isOn(m) ? nowWords(m) : stageWords(m));
  say(panel.about.lastChild, m.topic);
  say(panel.failure, m.stage === 'done' && m.error ? `There is no summary. ${m.error}` : m.error);
  const shape = JSON.stringify(m.summary);
  if (shape !== panel.shape) {
    panel.shape = shape;
    panel.outcome.replaceChildren(...PARTS.filter(([part]) => m.summary?.[part].length).map(([part, title]) =>
      el('div', { className: `part ${part}` }, el('h3', { textContent: title }), el('ul', { className: 'points' }, ...m.summary[part].map((p) => el('li', { textContent: visible(p) }))))));
  }
  place(panel.people, m.people.map((p) => personNode(panel, p, m)));
  say(panel.left, m.left.map((p) => `${p.name} did not take part: ${p.why}`).join(' '));
  place(panel.body, [panel.about, ...(m.error ? [panel.failure] : []), ...(m.summary ? [panel.outcome] : []), panel.saidTitle, panel.people, ...(m.left.length ? [panel.left] : [])]);
}

function personNode(panel, p, m) {
  const where = `${m.id}|${p.id}`;
  let r = panel.rows.get(where);
  if (!r) {
    r = { name: el('b', { textContent: visible(p.name) }), words: el('p', { className: 'soft' }), said: el('div', { className: 'thread' }), many: 0 };
    r.node = el('div', {}, r.name, r.words, r.said);
    panel.rows.set(where, r);
  }
  const { tone, words } = personWords(p, m);
  r.node.className = `item ${tone}`;
  say(r.words, words);
  for (const s of p.said.slice(r.many)) r.said.append(el('div', {}, el('p', { className: 'soft', textContent: s.round ? `Reaction ${s.round}` : 'First answer' }), el('p', { className: 'words' }, ...pieces(visible(s.text)))));
  r.many = p.said.length;
  return r.node;
}
