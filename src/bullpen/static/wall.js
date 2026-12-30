// The wall of small screens: the last lines of everybody at once, grouped by project. A press on a screen opens that chat.
// What agents wrote is only ever shown as text.
import { make, place, put } from './dom.js';
import { topLead } from './family.js';
import { keep, kept } from './keep.js';
import { isStale, lookOf, statusText } from './status.js';

const POLL_MS = 2000, SLOW_MS = 15e3, ALL = 'bullpen-wall-all';
const RANK = { waiting: 0, working: 2, holding: 3, done: 4, open: 5, idle: 5, asleep: 6 };
export const ELSEWHERE = 'No project';

/** Who needs the user comes first, then who has news in the chat, then who is at work. */
export function rank(w, now, news) {
  const look = lookOf(w, now);
  return isStale(w) ? 7 : look !== 'waiting' && news ? 1 : RANK[look];
}

/** On the small wall is everybody who needs the user, has news, is at work or has just finished. */
export const busyOnes = (workers, now, news) => workers.filter((w) => rank(w, now, news(w.id)) <= RANK.done);

/** [{name, people}], the project with somebody who needs the user first. A team stands with its lead. */
export function byProject(workers, topics, now, news) {
  const of = new Map((topics ?? []).filter((t) => t.project).flatMap((t) => t.workers.map((id) => [id, t.name]))), groups = new Map();
  for (const w of workers) {
    const name = of.get(w.id) ?? of.get(topLead(workers, w).id) ?? (w.place || ELSEWHERE);
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name).push(w);
  }
  const value = (w) => rank(w, now, news(w.id)), best = (people) => Math.min(...people.map(value));
  const out = [...groups].map(([name, people]) => ({ name, people: people.map((w, i) => [value(w), i, w]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map((x) => x[2]) }));
  return out.sort((a, b) => best(a.people) - best(b.people) || (a.name === ELSEWHERE) - (b.name === ELSEWHERE));
}

export class Wall {
  /** options: portrait(worker) gives a canvas, onPick(id), onToggle(), news(id) gives {words, bad, answer} or null, draft(id). */
  constructor(home, options) {
    Object.assign(this, { home, options, isOpen: false, state: null, screens: {}, v: '', cards: new Map(), timer: 0, asked: 0, selected: null });
    this.everybody = kept(ALL) === '1';
  }

  build() {
    this.who = make('button', 'key');
    this.who.addEventListener('click', () => { this.everybody = !this.everybody; keep(ALL, this.everybody ? '1' : '0'); this.draw(); });
    const shut = make('button', 'key', 'Back to the office');
    shut.addEventListener('click', () => this.close());
    this.count = make('p', 'caption');
    this.trouble = make('p', 'wall-trouble');
    this.trouble.setAttribute('role', 'alert');
    this.rows = make('div', 'wall-rows');
    this.box = make('section', '', make('header', 'ribbon', shut, this.who, this.count), this.trouble, this.rows);
    this.box.id = 'wall';
    this.box.setAttribute('aria-label', 'Everybody at once');
    this.box.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !this.selected) { e.stopPropagation(); this.close(); } });
    this.shut = shut;
    this.home.append(this.box);
  }

  open() {
    if (this.isOpen) return;
    if (!this.box) this.build();
    this.isOpen = true;
    this.box.hidden = false;
    document.body.classList.add('walled');
    this.options.onToggle();
    this.draw();
    this.shut.focus({ preventScroll: true });
    this.look();
  }

  close() {
    if (!this.isOpen) return;
    this.isOpen = false;
    this.asked += 1;
    clearTimeout(this.timer);
    this.box.hidden = true;
    document.body.classList.remove('walled');
    this.options.onToggle();
  }

  /** The screen of somebody, for the focus when their chat closes. */
  card(id) { return this.isOpen ? this.cards.get(id)?.node ?? this.shut : null; }

  sync(state, selected, offline) {
    const fresh = selected && selected !== this.selected;
    Object.assign(this, { state, selected, offline });
    if (!this.isOpen) return;
    this.draw();
    // The chat beside it takes room, and the screen that was pressed must not slip away.
    if (fresh) this.cards.get(selected)?.node.scrollIntoView({ block: 'nearest' });
  }

  async look() {
    clearTimeout(this.timer);
    const mine = ++this.asked;
    try {
      if (!document.hidden) {
        const r = await fetch(`api/wall?v=${this.v}`, { signal: AbortSignal.timeout(SLOW_MS) });
        if (!r.ok) throw new Error(await r.text());
        const { v, screens } = await r.json();
        if (mine !== this.asked) return;
        put(this.trouble, '');
        if (screens) { Object.assign(this, { v, screens }); this.draw(); }
      }
    } catch (e) {
      if (mine !== this.asked) return;
      put(this.trouble, `The screens show how it was before. ${e.name === 'TimeoutError' ? 'The bullpen server is slow to answer.' : e.name === 'TypeError' ? 'Lost contact with the bullpen server.' : e.message}`);
    }
    if (mine === this.asked) this.timer = setTimeout(() => this.look(), POLL_MS);
  }

  draw() {
    const workers = this.state?.workers ?? [], now = this.offline ? this.state.at : Date.now(), { news } = this.options;
    const some = busyOnes(workers, now, news), shown = this.everybody ? workers : some;
    put(this.who, this.everybody ? 'Only who is at work' : `Show all ${workers.length}`);
    put(this.count, this.everybody ? `${workers.length} here, ${some.length} at work or just done` : `${some.length} at work or just done`);
    const nodes = byProject(shown, this.state?.topics, now, news).map(({ name, people }) => {
      const group = this.group(name);
      put(group.title, name);
      place(group.list, people.map((w) => this.dress(w, now)));
      return group.node;
    });
    place(this.rows, nodes.length ? nodes : [this.empty ??= make('p', 'wall-empty', 'Nobody is at work right now.')]);
    const here = new Set(workers.map((w) => w.id));
    for (const id of this.cards.keys()) if (!here.has(id)) this.cards.delete(id);
  }

  group(name) {
    this.groups ??= new Map();
    if (!this.groups.has(name)) {
      const title = make('h2', '', name), list = make('div', 'wall-screens');
      this.groups.set(name, { title, list, node: make('section', 'wall-group', title, list) });
    }
    return this.groups.get(name);
  }

  dress(w, now) {
    let c = this.cards.get(w.id);
    if (!c) {
      const face = make('span', 'wall-face'), name = make('b'), state = make('span', 'wall-state'), lines = make('span', 'wall-lines'), foot = make('span', 'wall-foot');
      const node = make('button', 'wall-screen', make('span', 'wall-top', face, name, state), lines, foot);
      node.addEventListener('click', () => this.options.onPick(w.id));
      this.cards.set(w.id, (c = { node, face, name, state, lines, foot, drawn: '' }));
    }
    const look = lookOf(w, now), stale = isStale(w), letter = this.options.news(w.id), draft = !letter && this.options.draft(w.id);
    if (!c.face.firstChild) c.face.append(this.options.portrait(w));
    put(c.name, w.name);
    put(c.state, statusText(w, now));
    c.node.dataset.look = stale ? 'stale' : look;
    c.node.classList.toggle('little', Boolean(w.parent));
    c.node.setAttribute('aria-pressed', String(w.id === this.selected));
    put(c.foot, letter?.words ?? (draft ? 'Draft' : ''));
    c.foot.className = `wall-foot${letter?.bad ? ' bad' : letter?.answer ? ' answer' : ''}`;
    const said = this.screens[w.id], live = look === 'working' && !stale;
    const lines = said?.trouble ? [{ kind: 'note', text: said.trouble }] : said?.lines?.length ? said.lines : [{ kind: 'note', text: said ? 'Nothing to read here.' : 'Tuning in' }];
    const drawn = JSON.stringify([lines, live]);
    if (c.drawn !== drawn) {
      c.drawn = drawn;
      const last = lines.at(-1);
      // What stood there already keeps its element, so that only what is new moves.
      c.lines.replaceChildren(...lines.map((l) => make('span', `line ${l.kind}`, l.text)), ...(live && last.kind !== 'doing' ? [make('span', 'line cursor', w.activity ?? 'Working')] : []));
    }
    return c.node;
  }
}
