// The council's own window: ask a question, watch the answers come in side by side, read the verdict first.
// Everything a model wrote is shown as text and can do nothing here. Only the buttons start or stop a council.
import { CHAR_FOOT, CHAR_H, CHAR_W, drawCharacter } from './characters.js';
import { drawChamber, paintChamber } from './council-art.js';
import { isCloud, isOut, isRunning, outfit, progress, usual } from './council-words.js';
import { make, place, put } from './dom.js';
import { INK, RAMP } from './palette.js';
import { ONLY_TO_LOOK, mayAct, post } from './post.js';
import { prose } from './prose.js';

const FEWEST = 2, SCENE_MS = 100;
const MEMBER_FILES = 'Every member gets the file names and parts of the files. Files that look like they hold secrets stay out.';
const CLOUD_OUT = 'Free cloud models are not ticked with a project, because their providers may keep or train on what they get.';
const STEPS = ['answering', 'judging', 'writing'];
const PLACES = ['', 'First', 'Second', 'Third', 'Fourth', 'Fifth', 'Sixth', 'Seventh'];
// The chamber as the panel shows it, with room for the heads of the seats and a crown above them.
const VIEW = { w: 196, h: 106 }, ROOM = { x: 12, y: 30, w: 172, h: 74 };

const button = (cls, label, act) => { const b = make('button', cls, label); b.type = 'button'; b.addEventListener('click', act); return b; };
const count = (text) => text.trim().split(/\s+/).filter(Boolean).length;
const plural = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;
const time = (at) => new Date(at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

function portrait(m) {
  const c = Object.assign(document.createElement('canvas'), { width: CHAR_W, height: CHAR_H });
  drawCharacter(c.getContext('2d'), { kind: m.kind, look: outfit(m.id).look, dir: 's', pose: 'stand', frame: 0 }, CHAR_W / 2, CHAR_FOOT);
  c.setAttribute('aria-hidden', 'true');
  return c;
}

let backdrop = null;
function paintBackdrop() {
  backdrop = Object.assign(document.createElement('canvas'), { width: VIEW.w, height: VIEW.h });
  const g = backdrop.getContext('2d'), r = (c, x, y, w, h) => { g.fillStyle = c; g.fillRect(x, y, w, h); };
  r('#2b1b2e', 0, 0, VIEW.w, VIEW.h);
  for (let x = 0; x < VIEW.w; x += 28) { r('#3a2438', x + 3, 0, 22, 24); r('#4a2c42', x + 3, 23, 22, 1); r('#201424', x + 27, 0, 1, 26); }
  r(INK, 0, 26, VIEW.w, 2); r('#3b2c40', 0, 28, VIEW.w, VIEW.h);
  for (let y = 34; y < VIEW.h; y += 8) for (let x = (y / 8) & 1 ? 6 : 18; x < VIEW.w; x += 24) r('#45344b', x, y, 12, 1);
  paintChamber(g, ROOM);
}

export class CouncilPanel {
  constructor(council) {
    Object.assign(this, { council, shown: null, chosen: null, touched: false, allowed: '', order: '', sending: false, failed: '', cards: new Map(), drawn: '', painter: 0 });
    this.build();
  }

  get isOpen() { return this.box.open; }

  build() {
    this.scene = Object.assign(make('canvas', 'scene'), { width: VIEW.w, height: VIEW.h });
    this.scene.setAttribute('aria-hidden', 'true');
    this.title = make('h2', '', 'The council');
    this.title.id = 'council-title';
    this.state = make('p', 'state');
    this.state.setAttribute('role', 'status');
    this.trouble = make('p', 'trouble');
    this.trouble.setAttribute('role', 'alert');
    this.stop = button('key stop', 'Stop it', () => this.halt());
    const shut = button('key', 'Close', () => this.box.close());
    this.page = make('div', 'page');
    this.box = make('dialog', '', make('header', '', this.scene, make('div', 'head', this.title, this.state, this.trouble, make('div', 'keys', this.stop, shut))), this.page);
    this.box.id = 'council-panel';
    this.box.setAttribute('aria-labelledby', this.title.id);
    this.box.addEventListener('close', () => { clearInterval(this.painter); this.council.changed(); });
    // Escape closes this window and not the brain behind it as well.
    this.box.addEventListener('keydown', (e) => { if (e.key === 'Escape') e.stopPropagation(); });
    // Only a press that begins and ends outside closes it. Selecting text may end there too.
    let outside = false;
    this.box.addEventListener('pointerdown', (e) => { outside = e.target === this.box; });
    this.box.addEventListener('pointerup', (e) => { outside &&= e.target === this.box; });
    this.box.addEventListener('click', (e) => { if (outside && e.target === this.box) this.box.close(); });
    this.buildForm();
    this.buildCase();
    document.body.append(this.box);
  }

  buildForm() {
    this.question = Object.assign(make('textarea'), { rows: 4, id: 'council-question', placeholder: 'Which of these two plans should we pick, and why?' });
    this.question.addEventListener('input', () => this.updateForm());
    this.words = make('small');
    this.members = make('div', 'members');
    this.missing = make('small', 'missing');
    this.project = Object.assign(make('select'), { id: 'council-project' });
    this.about = make('div', 'about-project', Object.assign(make('label', '', 'Project it is about'), { htmlFor: this.project.id }), this.project);
    this.project.addEventListener('change', () => this.changeProject());
    this.allow = Object.assign(make('input'), { type: 'checkbox' });
    this.allow.addEventListener('change', () => { this.allowed = this.allow.checked ? this.asksFor() : ''; this.updateForm(); });
    this.allowing = make('span');
    this.consent = make('label', 'consent', this.allow, this.allowing);
    this.shared = make('small', 'shared');
    this.price = make('p', 'price');
    // Not a submit button, or Enter on a tick box would start a council.
    this.go = button('key go', 'Ask the council', () => this.start());
    this.why = make('small');
    this.earlier = make('div', 'earlier');
    const seats = make('fieldset', '', make('legend', '', 'Who sits at the table'), this.members, this.missing);
    this.form = make('form', 'ask', Object.assign(make('label', '', 'Your question'), { htmlFor: this.question.id }), this.question, this.words, seats, this.about, this.shared, this.consent, this.price, make('div', 'send', this.go, this.why), this.earlier);
    this.form.addEventListener('submit', (e) => e.preventDefault());
  }

  buildCase() {
    this.asked = make('p', 'question');
    this.steps = make('ol', 'steps');
    this.verdict = make('section', 'verdict');
    this.answers = make('div', 'answers');
    this.answers.tabIndex = 0;
    this.answers.setAttribute('role', 'group');
    this.answers.setAttribute('aria-label', 'Answers side by side');
    this.votes = make('details', 'votes');
    this.notes = make('div', 'notes');
    this.foot = make('p', 'foot');
    this.folder = button('key', 'Open folder', () => this.openFolder(this.shown));
    this.again = button('key', 'Ask something else', () => { this.askNext(); this.page.scrollTop = 0; this.update(); this.question.focus(); });
    this.case = make('div', 'case', this.asked, this.steps, this.verdict, this.notes, make('h3', '', 'Their answers'), this.answers, this.votes, this.foot, make('div', 'keys', this.again, this.folder));
  }

  /** Back to the form. The question of a council that broke off is still there to ask again. */
  askNext() {
    const c = this.council.data.councils.find((x) => x.id === this.shown);
    if (c?.lost && !this.question.value.trim()) this.question.value = c.question;
    this.shown = null;
  }

  /** The members that are ticked and can sit now. */
  picks() { return (this.council.data?.available ?? []).filter((m) => this.chosen?.has(m.id)); }

  /** The free cloud models that would get files of the project. */
  clouds() { return this.project.value ? this.picks().filter(isCloud) : []; }

  /** What the tick below the project allows. It counts only for this project and these models. */
  asksFor() { return JSON.stringify([this.project.value, this.clouds().map((m) => m.id)]); }

  changeProject() {
    if (!this.touched) this.chosen = null;
    else if (this.project.value) for (const m of this.clouds()) this.chosen.delete(m.id);
    this.allowed = '';
    this.updateForm();
  }

  /** Shows the council that is at the table, or the form if there is none. */
  open() {
    if (this.isOpen) return;
    this.shown = this.council.table?.id ?? null;
    this.failed = '';
    this.box.showModal();
    this.page.scrollTop = 0;
    this.update();
    this.paint();
    if (!this.council.calm()) this.painter = setInterval(() => this.paint(), SCENE_MS);
    this.council.poll();
  }

  paint() {
    if (!backdrop) paintBackdrop();
    const g = this.scene.getContext('2d'), { council } = this;
    g.imageSmoothingEnabled = false;
    g.drawImage(backdrop, 0, 0);
    drawChamber(g, ROOM, council.scene(performance.now()), council.calm() ? 0 : performance.now() / 1000);
  }

  // What the user does ------------------------------------------------------------

  async act(path, body) {
    this.sending = true;
    this.failed = '';
    this.update();
    try {
      return await post(path, body);
    } catch (error) {
      this.failed = error.message;
      return null;
    } finally {
      this.sending = false;
      await this.council.poll();
      this.update();
    }
  }

  async start() {
    if (this.sending || this.problem()) return;
    const asked = { question: this.question.value.trim(), members: this.picks().map((m) => m.id), project: this.project.value || null };
    if (this.clouds().length) asked.cloud_files = true;
    const begun = await this.act('api/council/start', asked);
    if (!begun) return;
    this.question.value = '';
    this.allowed = '';
    this.shown = begun.id ?? this.council.running?.id ?? null;
    this.page.scrollTop = 0;
    this.update();
  }

  openFolder(id) {
    if (!this.sending) this.act('api/council/open', { id });
  }

  async halt() {
    const { council } = this, live = council.running;
    if (!live || live.stopping || this.sending) return;
    council.halted = live.id;
    live.stopping = true;
    council.changed();
    if (await this.act('api/council/stop', { id: live.id })) return;
    council.halted = null;
    await council.poll();
  }

  /** Why the council cannot be asked yet, or ''. */
  problem() {
    const { data, trouble, running } = this.council;
    if (!mayAct()) return ONLY_TO_LOOK;
    if (!data) return trouble || 'Looking who is available';
    if (data.looking) return 'Looking who is available';
    const { words: most, letters, most: seats, mostLocal, least = FEWEST } = data.limits;
    if (running) return 'One council at a time. This one is still sitting.';
    if (data.available.length < least) return 'A council needs at least two models, and Bullpen did not find that many.';
    const words = count(this.question.value);
    if (!words) return 'Type a question first.';
    if (most && words > most) return `The question is too long by ${plural(words - most, 'word')}.`;
    if (letters && this.question.value.trim().length > letters) return `The question is too long. It can have ${letters.toLocaleString('en')} characters.`;
    const picks = this.picks();
    if (picks.length < least) return `Pick at least ${least} members.`;
    if (seats && picks.length > seats) return `At most ${seats} members fit at the table.`;
    if (mostLocal && picks.filter((m) => m.kind === 'ollama').length > mostLocal) return `At most ${mostLocal} models that run on this PC at once.`;
    if (this.project.value && !this.projects().includes(this.project.value)) return `${this.project.value} is not on the blackboard any more. Pick another project, or none.`;
    if (this.clouds().length && this.allowed !== this.asksFor()) return 'Allow the free cloud model the project files, or untick it.';
    return '';
  }

  projects() { return this.council.data?.projects ?? this.council.topics.filter((t) => t.project).map((t) => t.name); }

  // What is shown -------------------------------------------------------------------

  update() {
    if (!this.isOpen) return;
    const { data, trouble } = this.council, c = data?.councils.find((x) => x.id === this.shown), live = this.council.running;
    put(this.trouble, this.failed || trouble);
    put(this.state, c ? progress(c) : live ? 'Sitting on another question' : 'Several models answer your question, vote on the answers, and one writes the verdict.');
    this.stop.hidden = !live;
    this.stop.disabled = this.sending || Boolean(live?.stopping);
    put(this.stop, live?.stopping ? 'Stopping' : 'Stop it');
    place(this.page, [c ? this.case : this.form]);
    if (c) this.updateCase(c); else this.updateForm();
    if (this.council.calm()) this.paint();
  }

  updateForm() {
    const { data } = this.council, available = data?.available ?? [];
    if (available.length) this.chosen ??= new Set(usual(available, Boolean(this.project.value)));
    const key = JSON.stringify(available);
    if (key !== this.listed) { this.listed = key; this.members.replaceChildren(...available.map((m) => this.chair(m))); }
    for (const tick of this.members.querySelectorAll('input')) tick.checked = Boolean(this.chosen?.has(tick.value));
    put(this.missing, (data?.missing ?? []).map((m) => `${m.name} cannot sit here now. ${m.why}`).join(' '));
    // A chosen project that has gone stays in the list, or the council would silently be asked without it.
    const names = this.projects(), was = this.project.value, gone = was && !names.includes(was) ? [was] : [], offered = JSON.stringify([names, gone]);
    if (offered !== this.offered) {
      this.offered = offered;
      this.project.replaceChildren(new Option('None, just the question', ''), ...names.map((n) => new Option(n, n)), ...gone.map((n) => new Option(`${n}, not on the blackboard now`, n)));
      this.project.value = was;
    }
    this.about.hidden = !names.length && !gone.length;
    const clouds = this.clouds(), left = this.project.value && !clouds.length && available.some(isCloud);
    put(this.shared, this.project.value ? `${MEMBER_FILES}${left ? ` ${CLOUD_OUT}` : ''}` : '');
    this.consent.hidden = !clouds.length;
    this.allow.checked = Boolean(clouds.length) && this.allowed === this.asksFor();
    put(this.allowing, clouds.length ? `Send parts of the files in ${this.project.value} to ${clouds.map((m) => m.name).join(' and ')} too. The provider may keep them or train on them.` : '');
    const words = count(this.question.value), most = data?.limits.words;
    put(this.words, most ? `${words} of at most ${plural(most, 'word')}` : plural(words, 'word'));
    this.words.classList.toggle('over', Boolean(most) && words > most);
    const why = this.problem();
    put(this.price, this.picks().length ? cost(this.picks(), data) : '');
    put(this.why, why);
    this.go.disabled = this.sending || Boolean(why);
    put(this.go, this.sending ? 'Calling them in' : 'Ask the council');
    this.updateEarlier(data?.councils ?? [], data?.saved ?? []);
  }

  chair(m) {
    const tick = Object.assign(make('input'), { type: 'checkbox', value: m.id });
    tick.addEventListener('change', () => { this.touched = true; if (tick.checked) this.chosen.add(m.id); else this.chosen.delete(m.id); this.updateForm(); });
    const label = make('label', 'chair', tick, portrait(m), make('b', '', m.name), make('small', '', m.note ?? ''));
    label.style.setProperty('--robe', outfit(m.id).robe[2]);
    return label;
  }

  /** Those that the server still knows in full open here. Of the others there is the file. */
  updateEarlier(councils, saved) {
    const key = JSON.stringify([councils.map((c) => [c.id, c.state]), saved.map((s) => s.id)]);
    if (key === this.past) return;
    this.past = key;
    const newest = [...councils, ...saved.filter((s) => !councils.some((c) => c.id === s.id))].sort((a, b) => new Date(b.at) - new Date(a.at));
    this.earlier.replaceChildren(...(newest.length ? [make('h3', '', 'Asked before'), ...newest.map((c) => {
      const b = button('past', '', () => { if (!c.members) { this.openFolder(c.id); return; } this.shown = c.id; this.page.scrollTop = 0; this.update(); });
      b.append(make('span', '', c.question), make('small', '', `${time(c.at)}, ${c.members ? progress(c).toLowerCase() : 'open its folder'}`));
      return b;
    })] : []));
  }

  updateCase(c) {
    const { id } = c, fresh = id !== this.current;
    if (fresh) { this.current = id; this.cards.clear(); this.drawn = ''; this.order = ''; this.votes.open = false; }
    put(this.asked, c.question);
    put(this.foot, footOf(c));
    const cards = ranked(c), order = cards.map((m) => m.id).join('\n');
    place(this.answers, cards.map((m) => this.card(c, m)));
    // The browser keeps the old card in view when they change places, which hides the winner.
    if (order !== this.order) { this.order = order; this.answers.scrollLeft = 0; }
    put(this.again, c.lost ? 'Ask it again' : 'Ask something else');
    const key = JSON.stringify([c.state, c.verdict, c.agreed, c.disagreed, c.judgements, c.members.map((m) => [m.name, Boolean(m.answer), isOut(m)]), c.notes, c.saved]);
    if (key === this.drawn) return;
    this.drawn = key;
    this.steps.hidden = !isRunning(c);
    this.steps.replaceChildren(...STEPS.map((step, i) => {
      const at = STEPS.indexOf(c.state), li = make('li', i < at ? 'past' : i === at ? 'now' : '', ['Answers', 'Votes', 'Verdict'][i]);
      if (i === at) li.setAttribute('aria-current', 'step');
      return li;
    }));
    this.verdict.replaceChildren(...verdictOf(c));
    this.verdict.className = `verdict ${c.verdict ? '' : 'none'}`;
    this.updateVotes(c);
    this.notes.replaceChildren(...(c.notes ?? []).map((n) => make('p', '', n)));
    this.folder.hidden = c.saved !== true;
  }

  // Cards stay the same elements, so that reading one is not disturbed while the others come in.
  card(c, m) {
    let k = this.cards.get(m.id);
    if (!k) {
      const parts = { place: make('span', 'rank'), text: make('div', 'answer'), says: null };
      const head = make('div', 'by', portrait(m), make('b', '', named(m)), parts.place);
      k = { ...parts, node: make('article', 'card', head, parts.text) };
      k.text.tabIndex = 0;
      k.node.style.setProperty('--robe', outfit(m.id).robe[2]);
      this.cards.set(m.id, k);
    }
    const says = m.answer || (isRunning(c) && m.partial) || (isOut(m) ? m.error || (c.state === 'stopped' ? 'Stopped before it answered.' : 'It dropped out.') : isRunning(c) ? m.doing || 'Thinking' : 'It did not get to answer.');
    if (says !== k.says) { k.says = says; k.text.replaceChildren(m.answer || says === m.partial ? prose(says) : make('p', 'waiting', says)); }
    k.node.classList.toggle('best', m.rank === 1);
    k.node.classList.toggle('unfinished', !m.answer);
    k.node.classList.toggle('out', isOut(m));
    put(k.place, m.rank ? `${PLACES[m.rank] ?? `Number ${m.rank}`}${m.rank === 1 ? ' place' : ''}` : '');
    return k.node;
  }

  updateVotes(c) {
    const name = (id) => { const m = c.members.find((x) => x.id === id); return m ? named(m) : id; };
    this.votes.hidden = !c.judgements.length;
    const summary = this.votes.firstElementChild ?? this.votes.appendChild(make('summary'));
    put(summary, `How they voted (${c.judgements.length})`);
    this.votes.replaceChildren(summary, ...c.judgements.map((j) => make('div', 'vote', make('b', '', name(j.by)), make('ol', '', ...j.order.map((x) => make('li', '', name(x)))), ...(j.notes?.length ? j.notes.map((n) => make('p', '', `${name(n.id)}: ${n.good} But: ${n.bad}`)) : [make('p', '', j.why ?? '')]))));
  }
}

const named = (m) => (m.letter ? `${m.letter}, ${m.name}` : m.name);

const ranked = (c) => (isRunning(c) ? c.members : [...c.members].sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99)));

/** What the press on the button will use, said before it. */
export function cost(chosen, { limits, chair }) {
  const n = chosen.length, writes = chair !== null, claude = chosen.filter((m) => m.upTo).reduce((sum, m) => sum + m.upTo, chair?.upTo ?? 0);
  return [
    `${plural(n, 'answer')}, ${plural(n, 'vote')}${writes ? ' and 1 verdict' : ''}, so up to ${plural(2 * n + (writes ? 1 : 0), 'model call')}.`,
    claude ? `Claude's part stops at about $${claude.toFixed(2)} and counts toward your Claude plan.` : 'Claude and Codex count toward your plans.',
    writes ? (chair ? `${chair.name} writes the verdict.` : '') : 'Claude Code is not on this PC, so nobody writes a verdict.',
    limits.minutes ? `It ends after ${plural(Math.ceil(limits.minutes), 'minute')} at the latest.` : '',
  ].filter(Boolean).join(' ');
}

function verdictOf(c) {
  const list = (cls, title, items) => (items?.length ? [make('div', cls, make('h4', '', title), make('ul', '', ...items.map((x) => make('li', '', x))))] : []);
  if (c.verdict) {
    const sides = [...list('agreed', 'They agreed', c.agreed), ...list('disagreed', 'They disagreed', c.disagreed)];
    return [make('h3', '', c.by ? `The verdict, by ${c.by}` : 'The verdict'), prose(c.verdict), ...(sides.length ? [make('div', 'sides', ...sides)] : [])];
  }
  const words = isRunning(c) ? 'The verdict appears here once everybody has answered and voted.' : c.state === 'stopped' ? 'You stopped this council before there was a verdict.' : 'There is no verdict. The answers that came in are below.';
  return [make('p', '', words)];
}

function footOf(c) {
  const spent = !c.cost_usd ? '' : `$${c.cost_usd.toFixed(2)} of use`, took = c.minutes == null ? '' : c.minutes < 1 ? 'less than a minute' : plural(Math.round(c.minutes), 'minute');
  const used = [spent, took].filter(Boolean).join(' and '), saved = typeof c.saved === 'string' ? `Saved in ${c.saved}` : c.saved ? 'Saved in the Bullpen Councils folder in your user folder' : '';
  return [used && `${isRunning(c) ? 'So far' : 'It took'} ${used}.`, saved && `${saved}.`].filter(Boolean).join(' ');
}
