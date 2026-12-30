// The hired teams: the form for a new project, the card of each team and the button that stops one.
// A team is started only by words that the user typed here or in the manager's box, and they all go through the
// manager. What the plan and the agents wrote is shown as text and never sent anywhere.
import { alertLine, checkText, closeTitled, connect, dock, el, fillManager, key, openManager, place, post, refresh, say, visible } from './manager.js';
import { colourOf, pennant, BADGE } from './project-badge.js';
import { under } from './family.js';
import { FEWEST, MOST, MOST_TEAMS, TOOLS, agents, byNeed, calling, canAdd, canJoin, canStartRest, foldersFor, keepTeams, planWords, sentence, stateOf, stateWords, tally, teamFault, togetherWords, windows } from './team-words.js';

const ASK_MS = 30_000, STOP_MS = 90_000, SURE_MS = 5000, LOOK_AGAIN_MS = 4000, TRY_AGAIN_MS = 30_000;
const TEAM = 'Team', NEW = 'New project';

const CSS = `
.team > * + *, .words + .team { margin-top: 10px; }
.team > h3 { display: flex; align-items: center; gap: 10px; font-size: 26px; color: var(--mark); }
.team svg { flex: none; width: 21px; height: 24px; shape-rendering: crispEdges; }
.team p, .team dd { overflow-wrap: anywhere; }
.call { padding: 8px 12px 10px; background: var(--ink); border-left: 6px solid var(--waiting); }
.call > * + * { margin-top: 8px; }
.call b { display: block; font-weight: 400; font-size: 22px; color: var(--waiting); }
.parts { border-top: 3px solid var(--deep); }
.parts > li { padding: 8px 0 10px; border-bottom: 3px solid var(--deep); }
.top { display: grid; grid-template-columns: 12px minmax(0, 1fr) auto; column-gap: 10px; align-items: baseline; }
.top i { width: 12px; height: 12px; background: var(--state); }
.top b { font-weight: 400; font-size: 22px; }
.top span { color: var(--state); text-align: right; }
.parts p, .parts details { margin-left: 22px; }
.parts .long { color: var(--state); }
.parts summary, .past summary { min-height: 0; padding: 4px 0; font-size: 18px; color: #b4d6e8; }
.parts details > * + * { margin-top: 6px; }
.parts .key { margin: 8px 0 0 22px; }
.stop:hover { background: var(--bad); }
.stop.sure { background: var(--bad); box-shadow: inset 0 3px #d9737d, inset 0 -3px #571f30; }
.team + .team { padding-top: 14px; border-top: 4px solid var(--deep); }
.form > * + * { margin-top: 12px; }
.form textarea { min-height: 96px; }
select { display: block; width: 100%; min-height: 44px; padding: 4px 8px; border: 3px solid var(--deep); border-radius: 0; background: var(--ink); color: inherit; font: inherit; }
fieldset { margin: 0; padding: 0; border: 0; min-width: 0; }
legend { padding: 0; margin-bottom: 6px; }
.sizes { display: flex; }
.sizes label { position: relative; flex: 1 1 0; margin: 0 -3px 0 0; display: grid; place-items: center; min-height: 44px; border: 3px solid var(--deep); background: var(--ink); cursor: pointer; }
.sizes label:first-child { flex: 3 1 0; }
.sizes label:last-child { margin-right: 0; }
.sizes input { position: absolute; inset: 0; margin: 0; opacity: 0; cursor: pointer; }
.sizes label:has(:checked) { background: #34507d; box-shadow: inset 0 3px #7ba7d0, inset 0 -3px #1f2d4a; }
.sizes label:has(:focus-visible) { outline: 3px solid var(--bright); outline-offset: -3px; z-index: 1; }
.form .check { display: flex; gap: 10px; align-items: start; margin: 12px 0 0; min-height: 44px; cursor: pointer; }
.check input { flex: none; width: 24px; height: 24px; margin: 0; accent-color: #4f78ad; }
.heard { padding: 8px 12px 10px; background: #1f2d4a; border-left: 4px solid #4f78ad; white-space: pre-wrap; overflow-wrap: anywhere; }
`;

let sheet = null;
const known = new Map(), details = new Map(), cards = new Set(), ended = new Set();
const NOTHING = { wish: '', folder: '', size: '', mix: false };
// `ordering` is the sentence on its way to the manager. It outlives the form, which can be closed and opened again.
const kept = { ...NOTHING }, order = { ordering: '', problem: '' };
let office = { workers: [], projects: [], topics: [], fault: '' }, choose = () => {}, pass = null, onlyLook = '';

function styled(root) {
  if (!sheet) { sheet = new CSSStyleSheet(); sheet.replaceSync(CSS); }
  if (!root.adoptedStyleSheets.includes(sheet)) root.adoptedStyleSheets = [...root.adoptedStyleSheets, sheet];
}

/** News from the office, every time it looks around. */
export function updateTeams(state, { select }) {
  choose = select;
  const before = office.projects;
  office = { workers: state.workers, projects: state.projects ?? [], topics: state.topics ?? [], fault: teamFault(state) };
  for (const p of office.projects) known.set(p.id, p);
  if (before.some((p) => !isLive(p.id))) list.wanted = true;
  if ([...cards].some((c) => c.node.isConnected && !c.project && !c.lost)) list.wanted = true;
  if (list.wanted && pass && Date.now() - list.tried > (list.problem ? TRY_AGAIN_MS : LOOK_AGAIN_MS)) look().catch((e) => console.error('Asking for the teams failed', e));
  drawKey();
  for (const card of cards) if (card.node.isConnected) card.draw(); else cards.delete(card);
  open?.draw();
}

const isLive = (id) => office.projects.some((p) => p.id === id);
export const lastTeams = (state) => keepTeams(state, office.projects, ended);

// The teams that are over are not in the office state, so they are asked for. `at` is when the last good answer was asked for.
const list = { wanted: true, tried: -Infinity, at: 0, problem: '', running: null };
function look() {
  return (list.running ??= readList().finally(() => { list.running = null; }));
}

async function readList() {
  const at = list.tried = Date.now();
  list.wanted = false;
  try {
    const { projects } = await post('project/list', {}, ASK_MS);
    if (!Array.isArray(projects)) throw new Error('Bullpen gave an answer this page does not know.');
    details.clear();
    for (const p of projects) { details.set(p.id, p); if (!p.live && !isLive(p.id)) known.set(p.id, p); }
    Object.assign(list, { at, problem: '' });
  } catch (e) {
    Object.assign(list, { wanted: true, problem: e.message });
    throw e;
  } finally {
    drawKey();
    for (const card of cards) if (card.node.isConnected) card.draw();
  }
}

/** Called once the page may ask the server, so that earlier teams can be found before any panel was opened. */
export function watchTeams(token) {
  pass = token;
  connect({ token });
  look().catch((e) => console.error('Asking for the earlier teams failed', e));
}

const earlier = () => [...details.values()].filter((p) => !p.live && !isLive(p.id));
export const hasTeams = () => Boolean(office.projects.length || earlier().length || office.fault || list.problem);

// The button in the staff list, for whoever does not click on the blackboard.
function drawKey() {
  const button = document.getElementById('team-key'), { projects } = office;
  button.hidden = !hasTeams();
  if (button.hidden) return;
  const words = !projects.length ? (earlier().length ? 'Earlier teams' : 'Teams') : projects.length > 1 ? `${projects.length} teams, ${tally(projects.flatMap((p) => p.parts))}` : `${projects[0].name} team, ${tally(projects[0].parts)}`;
  if (button.textContent !== words) button.textContent = words;
  button.classList.toggle('past', !projects.length);
  button.classList.toggle('calls', projects.some((p) => calling(p.parts).length));
}

// Panels ----------------------------------------------------------------------

let open = null;

export function openTeam({ token, lookOnly }) {
  admit(token, lookOnly);
  const panel = dock(TEAM, 'Looking for the team');
  styled(panel.root);
  open = panel;
  teamPanel(panel);
}

export function openNewProject({ token, lookOnly, text = '' }) {
  admit(token, lookOnly);
  const panel = dock(NEW, 'One wish, a whole team');
  styled(panel.root);
  open = panel;
  if (text.trim()) kept.wish = text;
  newPanel(panel);
}

function admit(token, lookOnly) {
  pass = token;
  onlyLook = lookOnly;
  if (token) connect({ token });
}

export const closeTeams = () => { closeTitled(TEAM); closeTitled(NEW); open = null; };

function teamPanel(panel) {
  const own = new Map();
  panel.past = el('details', { className: 'past' }, el('summary'), el('div'));
  panel.none = el('p', { textContent: 'No team is at work.' });
  panel.look = el('p', { className: 'soft', textContent: onlyLook });
  panel.foot.append(pass ? key(NEW, () => openNewProject({ token: pass, lookOnly: onlyLook })) : panel.look);
  panel.load = async () => { if (pass) await look(); };
  panel.draw = () => {
    if (!panel.host.isConnected) { open = null; return; }
    const live = office.projects.map((p) => p.id);
    // One that has just ended stays in sight, with what came of it.
    for (const id of live) if (!own.has(id)) own.set(id, new Card(id, { full: true }));
    for (const card of own.values()) card.draw();
    const count = office.projects.flatMap((p) => p.parts), over = earlier().filter((p) => !own.has(p.id));
    say(panel.now, count.length ? tally(count) : 'Nobody here');
    say(panel.none, office.fault ? `Bullpen cannot read its teams right now. ${office.fault}` : 'No team is at work.');
    if (over.length && !panel.shown) { panel.shown = true; panel.past.open = !own.size; }
    drawPast(panel.past, over);
    place(panel.body, [...(own.size ? [...own.values()].map((c) => c.node) : [panel.none]), ...(over.length ? [panel.past] : [])]);
  };
  panel.pending = () => Boolean(pass);
  panel.draw();
  refresh(panel);
}

function drawPast(box, projects) {
  say(box.firstChild, `Earlier (${projects.length})`);
  const shape = JSON.stringify(projects);
  if (box.shape === shape) return;
  box.shape = shape;
  box.lastChild.replaceChildren(...projects.map((p) => el('div', { className: 'item' }, el('b', { textContent: visible(p.name) }),
    el('p', { textContent: visible(p.goal) }), el('p', { className: 'soft', textContent: visible(p.folder) }),
    ...p.parts.filter((x) => x.session).map((x) => el('p', { className: 'soft', textContent: visible(`${x.role}: ${resume(x)}`) })))));
}

const resume = (part) => (part.tool === 'claude' ? `claude --resume ${part.session}` : `session ${part.session}`);

// One team --------------------------------------------------------------------

function flag(mark) {
  const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', `-1 -1 ${BADGE.w + 2} ${BADGE.h + 2}`);
  svg.setAttribute('aria-hidden', 'true');
  for (const [color, x, y, w, h] of pennant(mark)) {
    const path = document.createElementNS(ns, 'path');
    path.setAttribute('d', `M${x} ${y}h${w}v${h}h${-w}z`);
    path.setAttribute('fill', color);
    svg.append(path);
  }
  return svg;
}

/** The card that stands in the manager's chat. It follows the team for as long as it is in sight. */
export function teamCard(id, root) {
  styled(root);
  const card = new Card(id, {});
  cards.add(card);
  card.draw();
  return card.node;
}

class Card {
  constructor(id, { full = false }) {
    this.id = id;
    this.full = full;
    this.rows = new Map();
    this.calls = new Map();
    this.name = el('span');
    this.title = el('h3', { tabIndex: -1 }, this.name);
    this.sum = el('p');
    this.goal = el('p', { className: 'words' });
    this.words = el('p', { className: 'heard' });
    this.folder = el('p');
    this.together = el('p', { className: 'soft' });
    this.plan = el('p', { className: 'soft' });
    this.list = el('ul', { className: 'parts' });
    this.told = el('p', { className: 'words' });
    this.told.setAttribute('role', 'status');
    this.problem = alertLine();
    this.stop = key('Stop the team', () => this.end(), 'key stop');
    this.join = key('Join the parts', () => this.act('join'));
    this.rest = key('Start the rest', () => this.act('rest'));
    this.add = key('Add a worker', () => fillManager(openManager(), `Add a worker to ${known.get(id).name} who `));
    this.keys = el('div', { className: 'row' }, this.join, this.rest, this.stop, this.add);
    this.fault = el('p', { className: 'problem' });
    this.empty = el('p', { className: 'soft' });
    this.born = Date.now();
    this.node = el('div', { className: 'team' });
  }

  // A team that is no longer in the office has no windows left, whatever was last seen of its parts.
  get project() {
    const live = office.projects.find((p) => p.id === this.id);
    if (live) return live;
    const last = known.get(this.id);
    return last && { ...last, over: true, unread: '', opening: false, parts: last.parts.map((p) => ({ ...p, worker: null, state: this.fate(p) })) };
  }

  /** Asked for after this card came, and not on the list. */
  get lost() { return list.at >= this.born && !details.has(this.id); }

  fate({ key, state }) {
    if (['stopped', 'closed', 'failed', 'not_started'].includes(state)) return state;
    return this.left?.includes(key) ? 'running' : this.ended?.includes(key) ? 'stopped' : 'closed';
  }

  // A pressed button can be gone afterwards, and without focus in the panel Escape would no longer close it.
  draw() {
    const root = this.node.getRootNode(), had = this.node.contains(root.activeElement);
    this.show();
    if (had && (!this.node.contains(root.activeElement) || root.activeElement.hidden)) this.title.focus({ preventScroll: true });
  }

  show() {
    const p = this.project;
    if (!p) {
      say(this.empty, this.lost ? 'Bullpen no longer has this team on its list.' : list.problem ? `This team could not be looked up. ${list.problem}` : office.fault ? `Bullpen cannot read its teams right now. ${office.fault}` : 'The team is on its way in.');
      place(this.node, [this.empty]);
      return;
    }
    if (!this.title.querySelector('svg')) { this.title.prepend(flag(p.mark)); this.node.style.setProperty('--mark', colourOf(p.mark)[3]); }
    say(this.name, `${p.name}, ${agents(p.parts.length)}`);
    say(this.sum, p.over ? 'This team is no longer at work. Its files are still there.' : `${tally(p.parts)}.`);
    say(this.fault, p.unread ? `Bullpen cannot read this team right now, so this is how it was last seen. ${p.unread}` : '');
    say(this.goal, p.goal);
    say(this.folder, `${p.mode === 'new' ? 'New folder' : 'Folder'}: ${p.folder}`);
    say(this.together, togetherWords(p));
    const strangers = [...new Set(p.parts.filter((x) => x.tool !== 'claude').map((x) => TOOLS[x.tool]))];
    say(this.plan, planWords(p.parts) + strangers.map((t) => ` Questions from ${t} do not show here, so look at its window.`).join(''));
    const said = this.full && details.get(this.id)?.words;
    if (said) say(this.words, said);

    const calls = p.over ? [] : calling(byNeed(p.parts)).map((x) => this.call(p, x));
    place(this.list, (this.full ? byNeed(p.parts) : p.parts).map((x) => this.row(p, x)));
    const only = p.over || p.unread;
    this.join.hidden = Boolean(only) || !canJoin(p);
    this.rest.hidden = Boolean(only) || !canStartRest(p);
    this.add.hidden = !this.full || Boolean(only) || !canAdd(p);
    this.stop.hidden = Boolean(p.over);
    const acts = pass && !p.over ? [this.keys] : [];
    const outcome = [...(this.told.textContent ? [this.told] : []), this.problem], fault = p.unread ? [this.fault] : [];
    place(this.node, this.full
      ? [this.title, ...fault, ...(p.over || office.projects.length > 1 ? [this.sum] : []), ...outcome, ...calls, ...acts, this.goal, ...(said ? [this.words] : []), this.folder, this.plan, this.list, this.together]
      : [this.title, ...fault, ...(p.over && !this.told.textContent ? [this.sum] : []), ...calls, this.folder, ...(p.over ? [] : [this.plan]), ...acts, ...outcome, this.list]);
  }

  call(project, part) {
    let c = this.calls.get(part.key);
    if (!c) {
      c = { title: el('b'), words: el('p'), open: key('', () => choose(c.worker)) };
      c.node = el('div', { className: 'call' }, c.title, c.words, c.open);
      this.calls.set(part.key, c);
    }
    c.worker = part.worker;
    const activity = office.workers.find((w) => w.id === part.worker)?.activity;
    say(c.title, part.state === 'at_door' ? `Look at the window of ${part.role}` : `${part.role} ${part.state === 'failed' ? 'could not start' : 'needs you'}`);
    say(c.words, part.state === 'failed' ? part.why || 'Windows gave no reason.'
      : part.state === 'waiting' ? activity ?? 'It has a question.'
      : `It may ask whether you trust the folder.${project.parts.some((x) => x.state === 'not_started') ? ' The others start after that.' : ''}`);
    say(c.open, `Go to ${part.role}`);
    c.open.hidden = !part.worker;
    return c.node;
  }

  row(project, part) {
    let r = this.rows.get(part.key);
    if (!r) {
      r = { role: el('b'), state: el('span'), about: el('p'), tool: el('p', { className: 'soft' }), open: key('', () => choose(r.worker)), task: el('p', { className: 'words' }), where: el('p', { className: 'soft' }), resume: el('p', { className: 'soft' }) };
      r.long = el('p', { className: 'long' });
      r.more = el('details', {}, el('summary', { textContent: 'Its task and folder' }), r.task, r.where, r.resume);
      r.node = el('li', {}, el('div', { className: 'top' }, el('i'), r.role, r.state));
      this.rows.set(part.key, r);
    }
    r.worker = part.worker;
    const { short, color } = stateOf(part), long = stateWords(project, part), helpers = part.worker ? under(office.workers, part.worker).length : 0;
    r.node.style.setProperty('--state', color);
    say(r.role, part.role);
    say(r.state, short);
    say(r.about, part.about);
    say(r.long, long);
    say(r.tool, [TOOLS[part.tool] ?? part.tool, part.joins && 'puts the parts together', helpers && `${helpers} ${helpers === 1 ? 'helper' : 'helpers'} at work`].filter(Boolean).join(', '));
    say(r.open, `Go to ${part.role}`);
    const task = details.get(this.id)?.parts.find((x) => x.key === part.key)?.task;
    say(r.task, task ?? '');
    say(r.where, [part.folder, part.branch && `branch ${part.branch}`].filter(Boolean).join(', '));
    say(r.resume, part.session ? `To bring it back later: ${resume(part)}` : '');
    const [top] = r.node.children, says = long.toLowerCase() !== short && !['waiting', 'at_door', 'failed'].includes(part.state) && (this.full || part.state === 'not_started');
    place(r.node, [top, r.about, r.tool, ...(says ? [r.long] : []), ...(this.full ? [r.more] : project.over && part.session ? [r.resume] : []), ...(part.worker && this.full && part.state !== 'waiting' ? [r.open] : [])]);
    return r.node;
  }

  end() {
    const n = windows(this.project.parts).length, { stop } = this;
    if (stop.classList.contains('sure')) return this.act('stop');
    stop.classList.add('sure');
    say(stop, n ? `Close ${n} ${n === 1 ? 'window' : 'windows'}? Files stay.` : 'Start nobody else? Files stay.');
    this.calm = setTimeout(() => this.settle(), SURE_MS);
  }

  settle() {
    clearTimeout(this.calm);
    this.stop.classList.remove('sure');
    say(this.stop, 'Stop the team');
  }

  async act(route) {
    const keys = [this.stop, this.join, this.rest, this.add], pressed = this[route];
    say(this.problem, '');
    for (const k of keys) k.setAttribute('aria-disabled', 'true');
    say(pressed, { stop: 'Closing the windows', join: 'Asking for the parts', rest: 'Opening the rest' }[route]);
    try {
      const { say: words, ended = [], left = [] } = await post(`project/${route}`, { id: this.id }, STOP_MS);
      const role = (k) => this.project.parts.find((p) => p.key === k)?.role ?? k;
      // The server's words name them already. Only what they leave out is added.
      say(this.told, [words, ...left.filter((l) => !words.includes(l.why)).map((l) => `${role(l.key)}: ${l.why}`)].join('\n'));
      if (route === 'stop') Object.assign(this, { ended, left: left.map((l) => l.key) });
      if (route === 'stop' && !left.length) stoppedNow(this.id);
    } catch (e) {
      say(this.problem, e.nothingSent ? e.message : `${e.message} Look at the windows themselves.`);
    }
    for (const k of keys) k.setAttribute('aria-disabled', 'false');
    this.settle();
    say(this.join, 'Join the parts');
    say(this.rest, 'Start the rest');
    this.draw();
  }
}

// While the teams cannot be read, only the answer to the button says that this one is over.
function stoppedNow(id) {
  if (!office.projects.find((p) => p.id === id)?.unread) return;
  ended.add(id);
  office.projects = office.projects.filter((p) => p.id !== id);
}

// A new project ---------------------------------------------------------------

function newPanel(panel) {
  panel.wish = el('textarea', { id: 'wish', rows: 4, value: kept.wish, placeholder: 'A page where my chess club can sign up for game nights' });
  panel.where = el('select', { id: 'where' });
  const size = (value, words) => {
    const input = el('input', { type: 'radio', name: 'size', value, checked: kept.size === value });
    if (value) input.setAttribute('aria-label', agents(Number(value)));
    return el('label', {}, input, words);
  };
  const sizes = el('fieldset', {}, el('legend', { textContent: 'How many agents' }), el('div', { className: 'sizes' }, size('', 'You decide'),
    ...Array.from({ length: MOST - FEWEST + 1 }, (_, i) => size(String(FEWEST + i), String(FEWEST + i)))));
  const mix = el('input', { type: 'checkbox', checked: kept.mix });
  panel.heard = el('p', { className: 'heard' });
  panel.problem = alertLine();
  panel.full = el('p', { className: 'problem' });
  panel.go = key('Hire the team', () => hire(panel), 'key main');
  panel.go.setAttribute('aria-describedby', 'cost');
  const changed = () => { order.problem = ''; panel.draw(); };
  panel.wish.addEventListener('input', () => { kept.wish = panel.wish.value; changed(); });
  panel.where.addEventListener('change', () => { kept.folder = panel.where.value; changed(); });
  sizes.addEventListener('change', (e) => { kept.size = e.target.value; changed(); });
  mix.addEventListener('change', () => { kept.mix = mix.checked; changed(); });

  panel.body.append(el('div', { className: 'form' },
    el('div', {}, el('label', { htmlFor: 'wish', textContent: 'What should they make?' }), panel.wish),
    el('div', {}, el('label', { htmlFor: 'where', textContent: 'Where' }), panel.where),
    sizes,
    el('label', { className: 'check' }, mix, el('span', { textContent: 'Give Codex and OpenCode a part too, if they are installed' })),
    el('div', {}, el('label', { textContent: 'The manager hears this. You can also type it in its box yourself.' }), panel.heard)));
  panel.foot.append(...(pass
    ? [el('p', { className: 'soft', id: 'cost', textContent: 'They start right away, each in a window of its own, and use your plan. They ask in that window before they change files or run commands.' }), panel.full, panel.problem, panel.go]
    : [el('p', { className: 'soft', textContent: onlyLook })]));

  panel.draw = () => {
    if (!panel.host.isConnected) { open = null; return; }
    drawFolders(panel);
    say(panel.heard, kept.wish.trim() ? wished() : 'Nothing yet.');
    const busy = office.projects.length >= MOST_TEAMS;
    say(panel.full, busy ? `${office.projects.map((p) => p.name).join(' and ')} are still at work, and ${MOST_TEAMS} teams is the most. Stop one first.` : '');
    panel.full.hidden = !busy;
    say(panel.problem, order.problem);
    say(panel.go, order.ordering ? 'Telling the manager' : 'Hire the team');
    panel.go.setAttribute('aria-disabled', String(busy || Boolean(order.ordering)));
  };
  panel.draw();
  if (!matchMedia('(pointer: coarse)').matches) panel.wish.focus({ preventScroll: true });
}

const wished = () => sentence({ wish: kept.wish, folder: kept.folder || null, size: kept.size || null, mix: kept.mix, beside: office.projects.length > 0 });

function drawFolders(panel) {
  const names = foldersFor(office.topics, office.projects);
  if (kept.folder && !names.includes(kept.folder)) names.push(kept.folder);
  const shape = JSON.stringify(names);
  if (shape === panel.names || panel.root.activeElement === panel.where) return;
  panel.names = shape;
  panel.where.replaceChildren(new Option('In a new folder', ''), ...names.map((n) => new Option(`In ${n}`, n)));
  panel.where.value = kept.folder;
}

async function hire(panel) {
  if (order.ordering) return;
  const text = wished(), wrong = kept.wish.trim() ? checkText(text) : 'Say what they should make first.';
  order.problem = wrong;
  if (wrong) { panel.draw(); panel.wish.focus(); return; }
  order.ordering = text;
  panel.draw();
  const form = () => (open?.go && open.host.isConnected ? open : null);
  try {
    await post('manager/say', { text }, ASK_MS);
    // Whoever has already begun with the next wish keeps it, and the form.
    const same = wished() === text;
    if (same) Object.assign(kept, NOTHING);
    order.ordering = '';
    if (same && form()) openManager(); else form()?.draw();
  } catch (e) {
    Object.assign(order, { ordering: '', problem: e.nothingSent ? `Nobody was hired. ${e.message}` : `${e.message} The manager may have got it. Ask the manager before you try again.` });
    form()?.draw();
  }
}
