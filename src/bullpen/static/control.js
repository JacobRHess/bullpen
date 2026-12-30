// What runs on every computer, and the buttons that change it. The list of what can be done is in control/control.py.
// A result stands here only once Bullpen has looked and seen it. Names come from other programs and are shown as text.
import { make, put } from './dom.js';
import { mayAct, openActing, post } from './post.js';

const POLL_MS = 4000, SOON_MS = 700, FRESH_MS = 90e3;
const STATES = { on: 'Running', off: 'Off', failed: 'Failed', starting: 'Starting', stopping: 'Stopping', unknown: 'Unknown' };
const TOOLS = { claude: 'Claude Code', codex: 'Codex', opencode: 'OpenCode' };
const ENDED = { doing: 'Under way', done: 'Done', failed: 'Not done', unsure: 'Not sure' };

export const gb = (bytes) => { const v = bytes / 2 ** 30; return v >= 0.95 ? `${v.toFixed(v < 10 ? 1 : 0)} GB` : `${Math.round(bytes / 2 ** 20)} MB`; };
export function span(seconds) {
  const m = Math.floor(seconds / 60);
  if (m < 1) return 'under a minute';
  if (m < 120) return `${m} min`;
  return m < 2880 ? `${Math.floor(m / 60)} hours` : `${Math.floor(m / 1440)} days`;
}
const clock = (ms) => new Date(ms).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
const when = (ms, now = Date.now()) => (new Date(ms).toDateString() === new Date(now).toDateString() ? clock(ms) : `${new Date(ms).toLocaleDateString([], { month: 'short', day: 'numeric' })}, ${clock(ms)}`);
const facts = (...parts) => parts.filter(Boolean).join(', ');

export function programWords(p) {
  return facts(p.state === 'on' && p.for !== null && `for ${span(p.for)}`, p.state === 'on' && p.memory !== null && `${gb(p.memory)} of memory`);
}

export function modelWords(m, now = Date.now()) {
  if (!m.loaded) return `${gb(m.size)}, not loaded. ${m.fit.words}`;
  const { left, memory, chip } = m.loaded, beside = memory - chip;
  // Ollama gives a time in a far year to a model that stays.
  const stays = left === null ? 'Bullpen cannot see until when' : left > 30 * 86400 ? 'it stays until you unload it' : `until ${clock(now + left * 1000)} if nobody asks it`;
  return `${facts(`Loaded, ${gb(memory)}`, beside > 2 ** 28 && `${gb(beside)} of it outside the graphics chip`, stays, m.busy ? 'answering now' : m.busy === null && 'Bullpen cannot see whether it is answering')}.`;
}

export function loadWords({ load, memory }) {
  const of = (x) => `${gb(x.used)} of ${gb(x.total)}`;
  return `${facts(load ? `Graphics chip ${load.busy}% busy with ${of(load)} in use` : 'Bullpen cannot read the graphics chip', memory && `main memory ${of(memory)}`)}.`;
}

function button(words, k, act, cls = 'key') {
  const b = make('button', cls, words);
  b.type = 'button';
  b.dataset.k = k;
  b.addEventListener('click', act);
  return b;
}

/** Draws a part anew only when what it shows is different, and keeps the focus where it was. */
function renew(node, shown, build) {
  const shape = JSON.stringify(shown);
  if (node.shape === shape) return;
  node.shape = shape;
  const k = node.contains(document.activeElement) ? document.activeElement.dataset?.k : null;
  node.replaceChildren(...build());
  if (k) (node.all?.('button') ?? [...node.querySelectorAll('button')]).find((b) => b.dataset.k === k)?.focus({ preventScroll: true });
}

export class ControlView {
  constructor() {
    this.trouble = make('p', 'trouble');
    this.trouble.setAttribute('role', 'status');
    this.only = make('p', 'only', 'This page can only look.', button('Open the page that can act', 'act', async () => { put(this.trouble, await openActing('')); }));
    this.computers = make('div', 'runs');
    this.log = make('section', 'history');
    this.spoken = make('div', 'unseen');
    this.spoken.setAttribute('role', 'status');
    this.node = make('div', 'control', this.trouble, this.only, this.computers, this.log, this.spoken);
    this.cards = new Map();
    // By the thing that a button is about: the question under it, or why nothing was done.
    this.under = new Map();
    this.mine = new Set();
    this.data = null;
    this.running = false;
  }

  start() { this.running = true; this.ask(); }
  stop() { this.running = false; clearTimeout(this.timer); this.round = (this.round ?? 0) + 1; }

  async ask() {
    clearTimeout(this.timer);
    const mine = (this.round = (this.round ?? 0) + 1);
    try {
      const r = await fetch('api/control', { signal: AbortSignal.timeout(20e3) });
      if (!r.ok) throw new Error(`The server answered ${r.status}.`);
      const found = await r.json();
      if (mine !== this.round) return;
      this.data = found;
      put(this.trouble, '');
      this.node.classList.remove('stale');
      this.draw();
    } catch (error) {
      if (mine !== this.round) return;
      put(this.trouble, error instanceof TypeError || error.name === 'TimeoutError' ? 'The bullpen server does not answer.' : error.message);
      this.node.classList.add('stale');
    }
    const soon = this.data?.computers.some((c) => !c.known && !c.trouble) || this.data?.log.some((e) => e.state === 'doing');
    if (this.running) this.timer = setTimeout(() => this.ask(), soon ? SOON_MS : POLL_MS);
  }

  /** One press: the server does it, asks once more, or says why not. */
  async press(order, sure) {
    const at = placeOf(order);
    this.under.set(at, { words: 'Asking the computer.' });
    this.draw();
    try {
      const { ask, doing } = await post('/api/control/press', sure ? { ...order, sure } : order, 40e3);
      if (ask) this.under.set(at, { words: ask.words, ask: ask.id, order }); else { this.under.delete(at); this.mine.add(doing); }
      if (ask) put(this.spoken, ask.words);
      if (doing && order.act === 'open') this.cards.get(order.computer).sent();
    } catch (error) {
      this.under.set(at, { words: error.message, bad: true });
      put(this.spoken, error.message);
    }
    this.draw();
    this.ask();
  }

  draw() {
    if (!this.data) return;
    this.only.hidden = mayAct();
    const { computers, log } = this.data;
    for (const c of computers) if (!this.cards.has(c.slug)) this.cards.set(c.slug, new Card(this, c.slug));
    const nodes = computers.map((c) => this.cards.get(c.slug).draw(c));
    if (nodes.some((n, i) => this.computers.children[i] !== n)) this.computers.replaceChildren(...nodes);
    for (const id of this.mine) {
      const e = log.find((x) => x.id === id);
      if (e && e.state !== 'doing') { this.mine.delete(id); put(this.spoken, `${e.words}: ${e.result}`); }
    }
    renew(this.log, log, () => [make('h3', '', 'What was done from here'), ...(log.length ? log.map((e) => make('p', e.state, make('b', '', `${when(e.at)}  ${e.words}`), make('small', '', `${ENDED[e.state]}${e.by === 'typed' ? ', typed to the manager' : ''}. ${e.result}`))) : [make('small', '', 'Nothing yet.')])]);
  }

  /** What stands under a thing: the question about it, or what came of the last press. */
  note(slug, what) {
    const under = this.under.get(`${slug} ${what}`);
    if (under) return under;
    const last = this.data.log.find((e) => e.computer === slug && (e.what ?? 'open') === what);
    if (!last || (last.state !== 'doing' && Date.now() - last.ended > FRESH_MS)) return null;
    return { words: last.state === 'doing' ? `${last.words}: under way.` : last.result, bad: ['failed', 'unsure'].includes(last.state), doing: last.state === 'doing' };
  }

  drawNote(note, at) {
    if (!note) return [];
    const p = make('div', note.ask ? 'ask' : note.bad ? 'said bad' : 'said', make('p', '', note.words));
    if (note.ask) p.append(button('Yes, do it', `${at} yes`, () => this.press(note.order, note.ask), 'key sure'), button('Leave it', `${at} no`, () => { this.under.delete(at); this.draw(); }));
    return [p];
  }
}

const placeOf = (order) => `${order.computer} ${order.what ?? 'open'}`;

class Card {
  constructor(view, slug) {
    this.view = view;
    this.slug = slug;
    this.title = make('h3');
    this.age = make('small');
    this.chip = make('div', 'chip');
    this.programs = make('div', 'programs');
    this.models = make('div', 'models');
    this.hire = this.form();
    this.desks = make('div', 'desks');
    this.rest = make('div');
    this.elsewhere = make('details', '', make('summary', '', 'Not from here'), this.rest);
    this.node = make('section', 'run', make('header', '', this.title, this.age), this.chip, this.programs, this.models, this.hire, this.desks, this.elsewhere);
  }

  form() {
    const field = (tag, words) => { const e = make(tag); e.setAttribute('aria-label', words); return e; };
    this.tool = field('select', 'Which program');
    this.project = field('select', 'Which project folder');
    this.task = field('textarea', 'First task');
    this.task.rows = 2;
    this.task.placeholder = 'First task, if you like';
    this.how = make('small');
    this.openNote = make('div');
    this.open = button('Open', 'open', () => {
      const task = this.task.value.trim();
      this.view.press({ computer: this.slug, act: 'open', tool: this.tool.value, project: this.project.value, ...(task ? { task } : {}) });
    });
    return make('details', 'hire', make('summary', '', 'Open somebody new'), make('div', 'fields', this.tool, this.project), this.task, this.how, this.open, this.openNote);
  }

  sent() { this.task.value = ''; }

  acts(what, list) {
    return mayAct() ? list.map(([words, act, off]) => {
      const b = button(words, `${what} ${act}`, () => this.view.press({ computer: this.slug, act, what }));
      b.disabled = Boolean(off);
      return b;
    }) : [];
  }

  row(name, state, words, what, list, cls = '') {
    const note = this.view.note(this.slug, what), waits = note?.ask || note?.doing;
    return make('div', `entry ${cls && `is-${cls}`}`, make('div', 'told', make('b', '', name), state && make('span', 'state', state), ' ', make('small', '', words)), make('div', 'acts', ...(waits ? [] : this.acts(what, list))), ...this.view.drawNote(note, `${this.slug} ${what}`));
  }

  draw(c) {
    put(this.title, c.name);
    put(this.age, c.trouble ? `${c.trouble}${c.known ? ` This was seen at ${when(c.at * 1000)}.` : ''}` : c.known ? '' : 'Looking');
    this.age.className = c.trouble ? 'off' : '';
    for (const part of [this.chip, this.programs, this.models, this.hire, this.desks, this.elsewhere]) part.hidden = !c.known;
    this.node.classList.toggle('stale', Boolean(c.trouble));
    if (!c.known) return this.node;
    const notes = (names) => names.map((n) => this.view.note(this.slug, n));
    const load = loadWords(c.chip);
    renew(this.chip, [c.chip.uses, c.chip.waits, load], () => [make('small', '', load), make('h4', '', 'On the graphics chip now'), ...c.chip.uses.map((w) => make('p', '', w)), ...c.chip.waits.map((w) => make('p', 'waits', w))]);
    renew(this.programs, [c.programs.map((p) => [p.key, p.state, programWords(p), p.kept]), c.comfy, c.holds && gb(c.holds), mayAct(), notes(c.programs.map((p) => p.key)), c.errors], () => this.drawPrograms(c));
    renew(this.models, [c.models?.map((m) => [m.name, modelWords(m)]), c.agents, mayAct(), notes((c.models ?? []).map((m) => m.name))], () => this.drawModels(c));
    this.drawForm(c);
    renew(this.desks, [c.desks, notes(c.desks.map((d) => d.id))], () => (c.desks.length ? [make('h4', '', 'Opened from here'), ...c.desks.map((d) => this.row(d.name, '', d.state === 'idle' ? 'Click it in the office to write to it.' : 'At work.', d.id, [['Put away', 'away']]))] : []));
    renew(this.rest, c.elsewhere.map((e) => [e.name, e.on, e.for && span(e.for), e.why]), () => [make('p', '', 'Shown only. The firewall, updates and whatever needs the administrator are not changed from Bullpen either.'), ...c.elsewhere.map((e) => make('p', '', make('b', '', e.name), make('small', '', `${facts(e.on ? 'Running' : 'Off', e.for && `for ${span(e.for)}`)}. ${e.why}`)))]);
    return this.node;
  }

  drawPrograms(c) {
    const words = { start: 'Start', stop: 'Stop', restart: 'Restart' };
    return [make('h4', '', 'Programs'), ...(c.errors.includes('units') ? [make('p', 'waits', 'Bullpen cannot see its services right now.')] : []), ...c.programs.map((p) => {
      const list = p.acts.map((a) => [words[a], a]), comfy = p.key === 'comfyui' && c.comfy;
      if (comfy) {
        if (comfy.running) list.push(['Stop its job', 'job']);
        if (comfy.waiting) list.push([`Clear its queue (${comfy.waiting})`, 'queue']);
        if (c.holds > 2 ** 28) list.push(['Empty its memory', 'free']);
      }
      const about = facts(programWords(p), comfy && c.holds !== null && `${gb(c.holds)} of graphics memory`, p.kept && 'started again by a script if it ends');
      return this.row(p.name, STATES[p.state], `${p.about}${about ? ` ${about[0].toUpperCase()}${about.slice(1)}.` : ''}`, p.key, list, p.state);
    })];
  }

  drawModels(c) {
    const agents = c.agents.length ? [make('p', '', `Loaded for the agents: ${c.agents.join(', ')}.`)] : [];
    if (!c.models) return [make('h4', '', 'Models'), make('p', 'waits', c.programs.some((p) => p.key === 'ollama' && p.state === 'off') ? 'Ollama is off.' : 'Ollama does not answer, so its models are unknown.')];
    return [make('h4', '', 'Models'), ...agents, ...c.models.map((m) => this.row(m.name, m.loaded ? 'Loaded' : '', modelWords(m), m.name, m.loaded ? [['Unload', 'unload']] : [['Load', 'load', m.fit.can === false]], m.loaded ? 'on' : ''))];
  }

  drawForm(c) {
    this.hire.hidden = !mayAct();
    const able = Object.keys(TOOLS).filter((t) => c.tools[t] === 'yes'), out = Object.keys(TOOLS).filter((t) => c.tools[t] === 'out');
    // Drawn anew only when the choice changes, or it would jump back while the user picks.
    for (const [select, values, words] of [[this.tool, able, (t) => TOOLS[t]], [this.project, c.projects, (p) => p]]) {
      const kept = select.value;
      renew(select, values, () => values.map((v) => { const o = make('option', '', words(v)); o.value = v; return o; }));
      if (values.includes(kept)) select.value = kept;
    }
    put(this.how, `${this.slug === 'pc' ? 'It opens in a window of its own on this PC and asks you there.' : `It gets a place in the room of ${c.name}, and you write to it from Bullpen.`}${out.length ? ` ${out.map((t) => TOOLS[t]).join(' and ')} is not logged in there.` : ''}${c.projects.length ? '' : ' Bullpen knows no project folder here yet.'}`);
    const note = this.view.note(this.slug, 'open');
    this.open.disabled = !able.length || !c.projects.length || Boolean(note?.doing);
    renew(this.openNote, note, () => this.view.drawNote(note, `${this.slug} open`));
  }
}
