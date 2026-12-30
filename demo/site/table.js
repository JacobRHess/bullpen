// The table talk in the window of the local AIs: who sits there and what it uses before the start, then the talk itself.
// Only presses in here start it, go on or give it more time.
import { button, make, place, put, select } from './dom.js';
import { costWords, joinEntries, more, plural, stripWords, tableWords } from './locals-words.js';
import { post } from './post.js';
import { prose } from './prose.js';
import { Tail } from './scroll.js';
import { hang } from './strips.js';

const POLL_MS = 500, REST_MS = 4000, PLAN_MS = 6000;
const PARTS = [['result', 'What came out'], ['differ', 'Where they differ'], ['open', 'Open points']];

export class TableTalk {
  constructor(computers, warn) {
    Object.assign(this, { computers, warn, on: false, picked: new Set(), people: null, plan: null, now: null, entries: [], drafting: false, rows: new Map(), said: new Map() });
    this.node = make('div', 'table-talk');
    this.buildForm();
    this.buildTalk();
  }

  buildForm() {
    this.topic = Object.assign(make('textarea'), { rows: 3, id: 'table-topic', maxLength: 1000, placeholder: 'Should the shop open on Sundays, and how would we find out cheaply?' });
    this.topic.addEventListener('input', () => this.drawForm());
    this.who = make('div', 'sitters');
    this.rounds = select('How many rounds', []);
    this.minutes = select('How long before it asks you', []);
    this.chair = select('Who sums it up', []);
    for (const s of [this.rounds, this.minutes, this.chair]) s.addEventListener('change', () => this.ask());
    this.lines = make('div', 'plan-lines');
    this.lines.setAttribute('role', 'status');
    this.go = button('Start the talk', () => this.start(), 'key main');
    this.past = make('div', 'earlier');
    this.form = make('div', 'table-form', Object.assign(make('label', '', 'What should they talk about?'), { htmlFor: 'table-topic' }), this.topic, make('h3', '', 'Who sits at the table'), this.who, make('div', 'options', this.rounds, this.minutes, this.chair), this.lines, this.go, this.past);
  }

  buildTalk() {
    this.about = make('p', 'topic-line');
    this.state = make('p', 'state');
    this.state.setAttribute('role', 'status');
    this.note = make('p', 'note');
    this.keys = {
      hour: button('Another hour', () => this.more(60), 'key main'),
      half: button('Another 30 minutes', () => this.more(30)),
      go: button('Go on', () => this.act('go')),
      pause: button('Pause', () => this.act('pause')),
      skip: button('Skip this turn', () => this.act('skip')),
      sum: button('End and sum up', () => this.act('end', { sum: true })),
      stop: button('End now', () => this.act('end', { sum: false })),
      again: button('Try the summary again', () => this.act('again')),
      on: button('Go on for 2 rounds', () => this.more(30, 2)),
      fresh: button('A new talk', () => { this.old = null; this.drafting = true; this.ask(); this.draw(); }),
    };
    this.seats = make('div', 'seats');
    this.summary = make('div', 'summary');
    this.log = make('div', 'locals-log');
    this.log.tabIndex = 0;
    this.log.setAttribute('role', 'log');
    this.log.setAttribute('aria-label', 'What they say');
    this.tail = new Tail(this.log);
    this.words = Object.assign(make('textarea'), { rows: 1, maxLength: 1000, placeholder: 'Say something to the table. The next one answers it.' });
    this.words.setAttribute('aria-label', 'Your words to the table');
    this.words.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!e.repeat) this.say(); } });
    this.mine = make('div', 'say', this.words, button('Say it', () => this.say(), 'key main'));
    this.cost = make('small');
    this.talk = make('div', 'talk-pane', this.about, this.state, this.note, make('div', 'keys', ...Object.values(this.keys)), this.seats, this.summary, this.log, make('div', 'to-latest', this.tail.jump), this.mine, this.cost);
  }

  show(on) {
    this.on = on;
    clearTimeout(this.timer);
    if (!on) return;
    this.draw();
    this.poll();
    this.look();
  }

  async look() {
    try {
      this.people = await post('api/table/people', {}, 60e3);
      if (!this.rounds.length) {
        this.rounds.append(...this.people.rounds.map((n) => new Option(`${n} rounds`, n, n === 4, n === 4)));
        this.minutes.append(...this.people.minutes.map((n) => new Option(n === 60 ? 'Asks you after an hour' : `Asks you after ${n} minutes`, n, n === 30, n === 30)));
      }
      this.draw();
      this.ask();
      if (this.people.looking && this.on) setTimeout(() => this.on && this.look(), 2000);
    } catch (e) { this.warn(e.message); }
  }

  async poll() {
    if (!this.on) return;
    clearTimeout(this.timer);
    try {
      this.take((await post('api/table/status', { have: this.now ? this.entries.length : 0 })).table);
      if (this.lost) { this.lost = false; this.warn(''); }
    } catch (e) { this.lost = true; this.warn(e.message); }
    if (this.isForm() && performance.now() - (this.asked ?? 0) > PLAN_MS) this.ask();
    if (this.on) this.timer = setTimeout(() => this.poll(), this.now?.active ? POLL_MS : REST_MS);
  }

  take(t) {
    if (t && t.id !== this.now?.id) { this.entries = []; this.log.replaceChildren(); this.said.clear(); }
    this.now = t;
    if (t) {
      this.entries = joinEntries(this.entries, t.entries, t.count);
      if (t.active) { this.drafting = false; this.old = null; }
    }
    this.draw();
  }

  isForm() { return !this.old && !this.now?.active && (this.drafting || !this.now); }

  draw() {
    if (!this.on) return;
    if (this.isForm()) { place(this.node, [this.form]); this.drawForm(); } else { place(this.node, [this.talk]); this.drawTalk(this.old ?? this.now, this.old?.entries ?? this.entries); }
  }

  // Before the start ----------------------------------------------------------------

  groups() {
    const locals = this.computers().map((c) => [c.name === 'This PC' ? 'On this PC' : `On ${c.name}`, c.models.map((m) => ({ id: m.id, name: m.name || m.model, about: `${m.name ? `${m.model}, ` : ''}${m.gb} GB, ${m.loaded ? 'loaded' : 'not loaded'}`, free: true }))]);
    const { clouds = [], sessions = [] } = this.people ?? {};
    return [...locals, ['In the cloud, without any tool', clouds.map((m) => ({ id: m.id, name: m.name, about: m.uses, free: true }))], ['Agents in your office. They only get words and are told to change nothing', sessions.map((w) => ({ id: w.id, name: w.name, about: [w.place, w.free ? 'free' : 'at work, so it is left alone'].filter(Boolean).join(', '), free: w.free }))]].filter(([, all]) => all.length);
  }

  drawForm() {
    const groups = this.groups(), shape = JSON.stringify(groups);
    if (shape !== this.shape) {
      this.shape = shape;
      const focused = document.activeElement?.value;
      this.who.replaceChildren(...groups.map(([title, all]) => make('fieldset', '', make('legend', '', title), ...all.map((m) => {
        const tick = Object.assign(make('input'), { type: 'checkbox', value: m.id, checked: this.picked.has(m.id), disabled: !m.free && !this.picked.has(m.id) });
        tick.addEventListener('change', () => { if (tick.checked) this.picked.add(m.id); else this.picked.delete(m.id); this.ask(); });
        return make('label', 'tick', tick, make('span', '', m.name), make('small', '', m.about));
      }))));
      if (focused) [...this.who.querySelectorAll('input')].find((i) => i.value === focused)?.focus();
    }
    const { plan } = this, fits = plan?.wish === this.wish();
    place(this.lines, fits ? [...plan.lines.map((l) => make('p', '', l)), ...plan.left.map((l) => make('p', 'note', `${this.nameOf(l.id)} cannot take part. ${l.why}`))] : [make('p', '', this.picked.size ? 'Looking what that needs' : 'Choose two to six.')]);
    this.chair.hidden = !fits || plan.chairs.length < 1;
    this.go.disabled = !fits || !plan.can || !this.topic.value.trim() || Boolean(this.starting);
    put(this.go, this.starting ? 'Calling them' : fits && plan.can && !this.topic.value.trim() ? 'Type a topic to start' : 'Start the talk');
    const past = this.people?.past ?? [], was = JSON.stringify(past);
    if (was !== this.pastShape) {
      this.pastShape = was;
      this.past.replaceChildren(...(past.length ? [make('h3', '', 'Earlier talks'), ...past.map((p) => { const b = button('', () => this.read(p.id), 'pick'); b.append(make('span', '', p.topic), make('small', '', p.began ? new Date(p.began).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : '')); b.disabled = !p.id; return b; })] : []));
    }
  }

  nameOf(id) { return this.groups().flatMap(([, all]) => all).find((m) => m.id === id)?.name ?? 'Somebody who left'; }

  wish() { return JSON.stringify([[...this.picked], this.rounds.value, this.minutes.value]); }

  async ask() {
    this.asked = performance.now();
    if (!this.picked.size || !this.rounds.value) { this.plan = null; this.drawForm(); return; }
    this.drawForm();
    const wish = this.wish(), n = this.turn = (this.turn ?? 0) + 1;
    try {
      const plan = await post('api/table/plan', { ids: [...this.picked], rounds: Number(this.rounds.value), minutes: Number(this.minutes.value), ...(this.chair.value ? { chair: this.chair.value } : {}) }, 60e3);
      if (n !== this.turn) return;
      this.plan = { ...plan, wish };
      this.chair.replaceChildren(...plan.chairs.map((c) => new Option(`${c.name} sums it up`, c.id, false, c.id === plan.chair)));
      this.warn('');
    } catch (e) { if (n === this.turn) this.warn(e.message); }
    if (this.isForm()) this.drawForm();
  }

  async start() {
    this.starting = true;
    this.drawForm();
    try {
      const { table } = await post('api/table/start', { ids: [...this.picked], topic: this.topic.value, rounds: Number(this.rounds.value), minutes: Number(this.minutes.value), chair: this.plan.chair, key: this.plan.key }, 60e3);
      this.topic.value = '';
      this.warn('');
      this.take(table);
      this.poll();
    } catch (e) { this.warn(e.message); this.ask(); }
    this.starting = false;
    this.draw();
  }

  async read(id) {
    try { this.old = (await post('api/table/read', { id })).table; this.log.replaceChildren(); this.said.clear(); this.draw(); } catch (e) { this.warn(e.message); }
  }

  // While they talk -----------------------------------------------------------------

  drawTalk(t, entries) {
    const { keys } = this, live = t.active && !this.old, over = !t.active;
    put(this.about, t.topic);
    put(this.state, over ? tableWords(t) : t.ending ? 'Ending' : `${tableWords(t)}${t.doing && t.speaking ? `. ${t.doing}` : ''}`);
    this.state.classList.toggle('asks', Boolean(t.needs || t.soon));
    put(this.note, [t.note, t.error, ...t.seats.filter((s) => s.note).map((s) => `${s.label}: ${s.note}`)].filter(Boolean).join(' '));
    const asks = live && (t.state === 'asks' || t.soon), mine = !this.old;
    keys.hour.hidden = keys.half.hidden = !asks;
    keys.go.hidden = !live || t.state !== 'paused';
    keys.pause.hidden = !live || t.state !== 'talking';
    keys.skip.hidden = !live || !t.speaking;
    keys.sum.hidden = keys.stop.hidden = !live;
    put(keys.stop, t.state === 'summing' ? 'Stop the summary' : 'End now');
    if (t.state === 'summing') keys.sum.hidden = true;
    keys.again.hidden = !mine || !t.again;
    keys.on.hidden = !mine || !over || t.state === 'failed';
    keys.fresh.hidden = !over;
    this.mine.hidden = !live || !['talking', 'paused', 'asks'].includes(t.state);
    this.drawSeats(t, live);
    const sum = JSON.stringify(t.summary);
    if (sum !== this.sum) {
      this.sum = sum;
      this.summary.replaceChildren(...PARTS.filter(([part]) => t.summary?.[part]?.length).map(([part, title]) => make('section', part, make('h3', '', title), make('ul', '', ...t.summary[part].map((p) => make('li', '', p))))));
    }
    const nodes = entries.map((e) => { let n = this.said.get(e.n); if (!n) this.said.set(e.n, (n = this.entry(e))); return n; });
    if (live && t.partial) nodes.push(this.writing(t));
    this.tail.change(() => place(this.log, nodes));
    put(this.cost, costWords(t));
  }

  drawSeats(t, live) {
    const shape = JSON.stringify([t.seats, t.speaking, t.called, live]);
    if (shape === this.seated) return;
    this.seated = shape;
    this.seats.replaceChildren(...t.seats.map((s) => {
      const b = button(s.id === t.called ? `${s.label} is next` : s.label, () => this.act('call', { id: s.id }), `key seat${s.id === t.speaking ? ' speaks' : ''}`);
      b.disabled = !live || !s.here || t.state === 'summing';
      b.title = !s.here ? `It has left. ${s.note}` : live ? `Let ${s.label} speak next` : '';
      return b;
    }));
  }

  entry(e) {
    const mine = e.who === 'user', node = make('article', mine ? 'mine' : 'its', make('b', '', mine ? 'You' : e.label));
    if (e.passed) node.append(make('p', 'off', 'Had nothing new to add.'));
    else if (e.repeats) node.append(make('details', '', make('summary', '', `Said again what ${e.repeats} had said, so the others do not get it`), make('p', '', e.text)));
    else node.append(prose(e.text));
    if (e.seconds) node.append(make('small', '', `Round ${e.round}, ${plural(e.seconds, 'second')}`));
    return node;
  }

  writing(t) {
    this.live ??= make('article', 'its going', make('b'), make('div', 'body'));
    put(this.live.firstChild, t.seats.find((s) => s.id === t.speaking)?.label ?? '');
    put(this.live.lastChild, t.partial);
    return this.live;
  }

  async act(what, body = {}) {
    try { this.warn(''); this.take((await post(`api/table/${what}`, body)).table); this.poll(); } catch (e) { this.warn(e.message); }
  }

  more(minutes, rounds = 0) { return this.act('more', { minutes, rounds }); }

  async say() {
    const text = this.words.value.trim();
    if (!text) return;
    try { this.warn(''); this.take((await post('api/table/say', { text })).table); this.words.value = ''; this.tail.toEnd(); } catch (e) { this.warn(e.message); }
  }
}

/** The line over the office while a talk goes on, and the notice before its time is over. */
export class TableStrip {
  constructor(open) {
    this.words = make('span');
    this.words.setAttribute('role', 'status');
    this.hour = button(more(60), () => this.more());
    this.node = make('div', '', this.words, this.hour, button('Open', () => { this.seen = null; this.node.hidden = true; open(); }));
    this.node.id = 'table-strip';
    this.node.hidden = true;
    hang(this.node, () => document.querySelector('main'));
  }

  sync(t, may) {
    const words = stripWords(t, this.seen);
    if (t?.active) this.seen = t.id;
    this.node.hidden = !words;
    put(this.words, words);
    this.node.classList.toggle('soon', Boolean(t?.active && (t.soon || t.needs)));
    this.hour.hidden = !may || !(t?.active && (t.soon || t.state === 'asks'));
    // Whoever has a desk also says it there.
    if (t?.active && t.last && t.last.who !== 'user' && this.told !== undefined && this.told !== `${t.id} ${t.count}`) dispatchEvent(new CustomEvent('bullpen-talk', { detail: { id: t.last.who, who: 'it', text: t.last.text } }));
    this.told = `${t?.id} ${t?.count}`;
  }

  async more() {
    this.hour.disabled = true;
    try { await post('api/table/more', { minutes: 60, rounds: 0 }); this.node.classList.remove('soon'); this.hour.hidden = true; } catch (e) { put(this.words, e.message); }
    this.hour.disabled = false;
  }
}

