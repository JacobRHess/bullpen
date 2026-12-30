// The manager and the loudspeaker: the panels in which the user types.
import { pieces } from './prose.js';
import { REPORT_CSS, drawKey, headline, reportNodes } from './reports.js';
import { openMail } from './mail.js';
import { NEEDED_CSS, NeededList } from './needed.js';

const POLL_MS = 2000, CALM_MS = 6000;
const ASK_MS = 30_000;
const LOOK_MS = 90_000;
const CLEAR_MS = 5000;
const HEAR_MS = 4000;
const MAX_TEXT = 4000;
const MAX_CLAUDE_TEXT = 800;
const PHONE = 800, PHONE_SHARE = 0.85;
const MAX_SHOUTS = 8;
const NEAR_END = 60;
const SHOUTS = 'bullpen-shouts';
const THREADS = 'bullpen-answers';
const KINDS = { claude: 'Claude Code', codex: 'Codex', opencode: 'OpenCode', ollama: 'Ollama' };
const STATES = { working: 'working', waiting: 'needs you', idle: 'idle', open: 'open' };
// [Square brackets] are for the user to fill in. Real names stay out: agents choose them.
export const EXAMPLES = [
  ['Ask', ['TLDR', 'Who is stuck?', 'What did I miss?', 'Usage left?']],
  ['Tell', ['Tell [name] to run the tests', 'Tell everyone to finish and commit', 'Pass on what [name] said to [name]']],
  ['Talk it over', ['Let [name] and [name] talk about the login page', 'Ask the council whether tabs or spaces are better']],
  ['More hands', ['Release 3 more chudlings', 'Call them back', 'Start a new Codex in [project]']],
];
const UNSENT = ['waiting', 'sending'];
const ARRIVED = ['sent', 'queued', 'unconfirmed', 'ready'];
// Fixed words, because a title is written by an agent and must not pass for the words of the user.
const PICKED = 'I mean this one.';

const CSS = `
:host { position: fixed; z-index: 20; display: block; }
* { box-sizing: border-box; }
[hidden] { display: none !important; }
section { --ink: #1d1621; --deep: #110c14; --wall: #2a2030; --lift: #3a2d42; --pick: #523f5e; --edge: #6b5577; --text: #efe3d0; --soft: #c3aebf; --bright: #ffe9a8; --waiting: #ffd166; --working: #8fe0a8; --bad: #8e3a48;
  height: 100%; display: flex; flex-direction: column; background: var(--wall); color: var(--text); border-left: 4px solid var(--deep); font: 20px/1.15 VT323, monospace; }
h2, h3, p, ul, blockquote { margin: 0; padding: 0; font-weight: 400; }
ul { list-style: none; }
:focus-visible { outline: 3px solid var(--bright); outline-offset: -3px; }
h2:focus, h3:focus { outline: none; }
.key { min-height: 44px; padding: 6px 12px 9px; border: 3px solid var(--deep); border-radius: 0; background: var(--lift); box-shadow: inset 0 3px var(--edge), inset 0 -3px var(--ink); color: inherit; font: inherit; text-align: left; cursor: pointer; overflow-wrap: anywhere; -webkit-tap-highlight-color: transparent; }
.key:hover { background: var(--pick); }
.key:active { box-shadow: inset 0 3px var(--ink); }
.key[aria-disabled=true] { color: var(--soft); background: var(--ink); box-shadow: none; cursor: default; }
.main { background: #34507d; box-shadow: inset 0 3px #7ba7d0, inset 0 -3px #1f2d4a; }
.main:hover { background: #41639a; }
header { flex: none; display: flex; align-items: start; gap: 12px; padding: 12px; background: #1f2d4a; border-left: 8px solid #4f78ad; }
header > div:not(.photo) { flex: 1; min-width: 0; }
.photo { flex: none; background: var(--ink); border: 3px solid var(--deep); box-shadow: inset 0 0 0 3px #34507d; }
.photo canvas { display: block; width: calc(var(--w) * 2px); height: calc(var(--h) * 2px); image-rendering: pixelated; }
h2 { font-size: 26px; line-height: 1; }
header p { margin-top: 5px; color: #b4d6e8; }
.trouble { flex: none; padding: 8px 12px 10px; background: var(--bad); overflow-wrap: anywhere; }
.body { position: relative; flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 14px 12px 20px; scrollbar-color: var(--edge) var(--deep); }
.body > * + * { margin-top: 14px; }
.soft { color: var(--soft); font-size: 18px; }
h3 { font-size: 22px; overflow-wrap: anywhere; }
.words { white-space: pre-wrap; overflow-wrap: anywhere; }
.words strong { font-weight: 400; color: #ffffff; }
.words code { font: 15px Consolas, monospace; color: #b4d6e8; }
.going { display: grid; gap: 6px; }
.going > div { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; align-items: center; padding-left: 10px; border-left: 4px solid var(--working); }
.turn > .title { color: var(--soft); font-size: 18px; }
.turn > .words { margin-top: 3px; padding: 8px 12px 10px; background: var(--lift); border-left: 4px solid var(--edge); }
.turn.you > .words { background: #1f2d4a; border-color: #4f78ad; }
.row { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.gap { margin-top: 12px; }
.stack { display: grid; gap: 10px; }
summary.key { display: inline-block; }
.kinds { margin-top: 10px; }
.kinds > * + * { margin-top: 10px; }
.kinds p { margin-bottom: 5px; }
.kinds .row { gap: 6px; }
.kinds .key { min-height: 38px; padding: 3px 9px 6px; }
.news { padding: 0 12px 4px; background: var(--deep); }
.news[open] { padding-bottom: 12px; }
.news .report > h3:first-child { display: none; }
label { display: block; margin-bottom: 6px; }
textarea { display: block; width: 100%; min-height: 84px; padding: 7px 10px; border: 3px solid var(--deep); border-radius: 0; background: var(--ink); color: inherit; font: inherit; resize: vertical; field-sizing: content; }
.body textarea { max-height: 60vh; }
footer { flex: none; padding: 12px; border-top: 4px solid var(--deep); }
footer > * + * { margin-top: 10px; }
.ask { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; }
.ask .key { text-align: center; }
textarea::placeholder { color: var(--soft); opacity: 1; }
footer textarea { min-height: 58px; max-height: 130px; resize: none; }
.problem { color: var(--waiting); overflow-wrap: anywhere; }
.item b { font-weight: 400; overflow-wrap: anywhere; }
.out li { padding: 6px 8px 8px; border-left: 4px solid var(--edge); overflow-wrap: anywhere; }
.out li + li { margin-top: 6px; }
.item { padding: 8px 12px 10px; background: var(--ink); border-left: 6px solid var(--edge); }
.item + .item { margin-top: 10px; }
.item.good { border-color: var(--working); }
.item.warn { border-color: var(--waiting); }
.item.bad { border-color: #d9737d; }
.item b { display: block; font-size: 22px; }
.item p { margin-top: 2px; overflow-wrap: anywhere; }
.item .words { padding: 6px 10px 8px; background: var(--lift); }
.item > * + * { margin-top: 8px; }
.told { margin-top: 10px; }
.told > * + * { margin-top: 8px; }
.told > .words, .thread .you { padding-left: 10px; border-left: 4px solid #4f78ad; white-space: pre-wrap; overflow-wrap: anywhere; }
.thread > div { margin-top: 10px; padding-top: 8px; border-top: 3px solid var(--deep); }
.out b { display: block; font-weight: 400; }
summary { min-height: 44px; padding: 10px 0; cursor: pointer; font-size: 22px; }
summary::marker { color: var(--soft); }
details > * + * { margin-top: 12px; }
footer summary { color: var(--soft); font-size: 18px; }
footer details > * + * { margin-top: 0; }
.about { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; align-items: center; padding-left: 10px; border-left: 4px solid var(--waiting); }
.about p { max-height: 4.6em; overflow-y: auto; overflow-wrap: anywhere; }
@media (max-width: 800px) {
  section { border: 0; border-top: 4px solid var(--deep); }
  header { padding: 6px 12px; align-items: center; }
  header p { margin-top: 2px; }
  .photo canvas { width: calc(var(--w) * 1px); height: calc(var(--h) * 1px); }
  footer { padding: 8px 12px; }
  footer > * + * { margin-top: 6px; }
}
@media (max-width: 800px), (pointer: coarse) { .hint { display: none; } }
`;

const kept = { news: null, needed: null, ask: '', filled: '', drafts: [], about: null, shout: '', backs: new Map(), results: new Map(), office: new Map(), told: new Set(), abouts: new Map() };
let open = null, pass = null, portraitOf = null, cardOf = null;

// Opening and closing ---------------------------------------------------------

// Dropping someone needs the token before any panel was opened, so the page can hand it over early.
export function connect({ token, portrait, card } = {}) {
  if (token) pass = token;
  if (portrait) portraitOf = portrait;
  if (card) cardOf = card;
  if (!pass) throw new Error('The panel needs the page token');
}

export function openManager({ token, portrait } = {}) {
  connect({ token, portrait });
  const panel = dock('Manager', 'Opening the door');
  if (portraitOf) {
    panel.photo = document.createElement('canvas');
    panel.top.prepend(el('div', { className: 'photo' }, panel.photo));
    panel.photo.setAttribute('aria-hidden', 'true');
  }
  managerPanel(panel);
  return panel;
}

export function openLoudspeaker({ token } = {}) {
  connect({ token });
  const panel = dock('Loudspeaker', 'One message to every agent');
  speakerPanel(panel);
  return panel;
}

export async function dropOnManager(worker) {
  const panel = openManager();
  const { lead, words } = await leadOf(panel, worker);
  if (open !== panel) return;
  kept.about = { id: lead?.id, words: lead ? `${words} Your message will be about ${lead.name}.` : words };
  drawAbout(panel);
}

export async function dropOnLoudspeaker(worker) {
  const panel = openLoudspeaker();
  const found = await leadOf(panel, worker), { words } = found;
  // Bullpen words a message for a chudling itself and gives it to the lead.
  const lead = found.lead && worker.parent ? { id: worker.id, name: worker.name } : found.lead;
  if (open !== panel) return;
  panel.picked.replaceChildren(el('p', { textContent: visible(words || 'The loudspeaker goes to everyone. You can also write only to this one.') }));
  if (lead) {
    const key = `only|${lead.id}`;
    kept.backs.set(key, kept.backs.get(key) ?? '');
    panel.only = { key, id: lead.id, name: lead.name };
  }
  panel.body.scrollTop = 0;
  panel.draw();
}

// The office animates these: bullpen-manager {mood}, bullpen-crew {ids}, bullpen-shout {ids}, bullpen-message {ids}
// for one on its way, and bullpen-arrived {ids} only for what the server saw arrive.
const tell = (what, detail) => dispatchEvent(new CustomEvent(`bullpen-${what}`, { detail }));

export function closeManager() { if (open?.title === 'Manager') close(); }
export function closeLoudspeaker() { if (open?.title === 'Loudspeaker') close(); }

function close() {
  const { host, covered, wasInert, watcher, place, opener, timer, hearing, escape } = open;
  const hadFocus = document.activeElement === host || document.activeElement === document.body;
  open = null;
  clearTimeout(timer);
  clearTimeout(hearing);
  watcher.disconnect();
  removeEventListener('resize', place);
  removeEventListener('keydown', escape, { capture: true });
  host.remove();
  if (covered) covered.inert = wasInert;
  tell('manager', { mood: 'idle' });
  if (hadFocus && opener?.isConnected) opener.focus({ preventScroll: true });
}

function dock(title, about) {
  const opener = open ? open.opener : document.activeElement;
  if (open) close();
  const host = document.createElement('div'), root = host.attachShadow({ mode: 'open' });
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(CSS + REPORT_CSS + NEEDED_CSS);
  root.adoptedStyleSheets = [sheet];

  const name = el('h2', { id: 'name', tabIndex: -1, textContent: title }), now = el('p', { textContent: about });
  now.setAttribute('role', 'status');
  const top = el('header', {}, el('div', {}, name, now), key('Close', close));
  const trouble = el('p', { className: 'trouble', hidden: true });
  trouble.setAttribute('role', 'alert');
  const body = el('div', { className: 'body', tabIndex: 0 }), foot = el('footer');
  const section = el('section', {}, top, trouble, body, foot);
  section.setAttribute('aria-labelledby', 'name');
  root.append(section);

  // The office page has its own shortcuts, which must not react to typing in here.
  for (const type of ['keydown', 'keyup', 'keypress']) host.addEventListener(type, e => e.stopPropagation());
  host.addEventListener('keydown', e => {
    if (e.key !== 'Escape' || e.isComposing) return;
    e.preventDefault();
    close();
  });

  // A button that goes away while it has the focus leaves it on the page, outside of the panel.
  const escape = e => {
    if (e.key !== 'Escape' || e.isComposing || document.activeElement !== document.body) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    close();
  };
  addEventListener('keydown', escape, { capture: true });

  // It lies over the staff list, or over the brain view in its place, and takes no room of its own.
  // So the office keeps its size and zoom.
  const covered = [...document.querySelectorAll('aside, #brain')].find(n => n.getBoundingClientRect().width), wasInert = covered?.inert;
  const place = () => {
    const at = covered?.getBoundingClientRect() ?? { left: Math.max(0, innerWidth - 350), top: 0, width: Math.min(350, innerWidth), height: innerHeight };
    // Something else took the place, such as the brain view of another agent.
    if (!at.width && open?.host === host) return close();
    const height = innerHeight * PHONE_SHARE;
    const box = innerWidth <= PHONE ? { left: 0, top: innerHeight - height, width: innerWidth, height } : at;
    for (const side of ['left', 'top', 'width', 'height']) host.style[side] = `${box[side]}px`;
  };
  const watcher = new ResizeObserver(place);
  if (covered) watcher.observe(covered);
  addEventListener('resize', place);
  place();
  document.body.append(host);
  open = { title, host, root, top, name, now, trouble, body, foot, covered, wasInert, watcher, place, opener, escape, blocks: new Map(), round: 0, timer: 0 };
  name.focus({ preventScroll: true });
  if (covered) covered.inert = true;
  return open;
}

// load() gets the news, draw() shows it, and pending() says whether more is to come.
async function refresh(panel) {
  clearTimeout(panel.timer);
  const round = ++panel.round, isOld = () => open !== panel || round !== panel.round;
  let again = true;
  try {
    const news = await panel.load();
    if (isOld()) return;
    panel.lost = false;
    const hadFocus = document.activeElement === panel.host;
    panel.draw(news);
    if (hadFocus && document.activeElement !== panel.host) panel.name.focus({ preventScroll: true });
    say(panel.trouble, '');
    again = panel.pending();
  } catch (e) {
    if (isOld()) return;
    say(panel.trouble, e.message);
    if (!e.status) { panel.lost = true; panel.draw(); }
    again = e.status !== 403;
  }
  if (again) panel.timer = setTimeout(refresh, panel.pace?.() ?? POLL_MS, panel);
}

// The manager -----------------------------------------------------------------

function managerPanel(panel) {
  panel.turns = new Map();
  panel.state = null;
  panel.body.setAttribute('role', 'log');
  panel.body.setAttribute('aria-label', 'Conversation with the manager');

  panel.intro = el('div', { className: 'intro', hidden: true },
    el('p', { textContent: 'Type what you want in your own words. It is done right away. If it is not clear who you mean, the manager asks.' }),
    examples(panel));
  panel.more = el('details', { hidden: true }, el('summary', { textContent: 'What you can type' }), examples(panel));
  panel.newsHead = el('summary', { textContent: 'Reading the report' });
  panel.newsBody = el('div');
  panel.news = el('details', { className: 'news' }, panel.newsHead, panel.newsBody);
  // The chat around it is a log, which would read out every change in here.
  panel.news.setAttribute('aria-live', 'off');
  panel.newsHead.addEventListener('click', () => { kept.news = !panel.news.open; });
  panel.needed = new NeededList({ onPress: item => goTo(panel, item), onToggle: isOpen => { kept.needed = isOpen; } });
  panel.trouble.after(panel.needed.node);
  panel.thinking = el('p', { className: 'soft', textContent: 'The manager is thinking. This can take a minute or two.' });
  panel.failure = el('div', { className: 'item bad' });
  panel.about = el('div', { className: 'about', hidden: true }, el('p'), key('Remove', () => { kept.about = null; drawAbout(panel); panel.box.focus(); }));

  panel.problem = alertLine();
  panel.early = false;
  panel.box = messageBox({ label: 'Message to the manager', placeholder: 'Message to the manager', text: kept.ask,
    keep: text => { kept.ask = text; panel.early = false; panel.problem.hidden = true; }, send: () => sayTo(panel) });
  panel.send = key('Send', () => sayTo(panel), 'key main');
  panel.stop = key('Stop', () => act(panel, 'stop'), 'key');
  panel.sum = key('Sum up the replies', () => sumUp(panel));
  panel.stop.hidden = true;
  panel.clear = key('Start over', () => startOver(panel));
  const hire = key('New project', () => tell('ask', { what: 'new project', text: panel.box.value }));
  hire.title = 'Hire a team of agents for one project';
  panel.going = el('div', { className: 'going', hidden: true });
  panel.foot.append(panel.going, panel.problem, panel.about, el('div', { className: 'ask' }, panel.box, el('div', { className: 'stack' }, panel.send, panel.stop, hire)),
    panel.more, el('details', {}, el('summary', { textContent: 'Sends extracts to Claude, on your plan.' }),
      el('p', { className: 'soft', textContent: "The manager uses your Claude plan. Your words, the agents' names and projects, and short extracts of their activity and replies go to Claude. Bullpen takes out what looks like a password or key, but it cannot catch every one." })));
  panel.draft = el('div', { className: 'about', hidden: true }, el('p', { textContent: 'The text you had not sent is kept.' }), key('Put it back', () => fill(panel, kept.drafts.pop())));
  panel.about.after(panel.draft);
  drawAbout(panel);
  drawDraft(panel);

  panel.load = async () => {
    // Not waited for: with many agents it takes longer than an answer.
    readReport(panel);
    const state = await post('manager/status', {}, ASK_MS);
    checkState(state);
    await watch();
    await meetOffice(state.turns.flatMap(t => [...t.messages.map(m => m.id), ...t.choices, kept.abouts.get(t.id)]).filter(Boolean));
    return state;
  };
  panel.draw = (state = panel.state) => { panel.state = state; drawManager(panel); };
  panel.pending = () => true;
  panel.pace = () => (panel.state.busy || panel.state.going || panel.writing || unwatched().length > 0 || !isOver({ items: sentItems(panel) }) ? POLL_MS : CALM_MS);
  panel.draw();
  focusBox(panel);
  refresh(panel);
}

function examples(panel) {
  return el('div', { className: 'kinds' }, ...EXAMPLES.map(([title, all]) => el('div', {}, el('p', { className: 'soft', textContent: title }),
    el('div', { className: 'row' }, ...all.map(words => key(words, () => fill(panel, words)))))));
}

// Who needs the user, what everyone did and what is new. The chat still works without it.
async function readReport(panel, route = '', body = {}) {
  if (panel.reading && !route) return;
  panel.reading = true;
  const round = panel.newsRound = (panel.newsRound ?? 0) + 1;
  try {
    const facts = await post(`manager/report${route}`, body, ASK_MS);
    if (round === panel.newsRound) drawReport(panel, facts);
  } catch (e) {
    if (round !== panel.newsRound) return;
    panel.newsKey = null;
    say(panel.newsHead, 'The report could not be read');
    panel.newsBody.replaceChildren(el('p', { className: 'problem', textContent: visible(e.message) }));
  } finally {
    if (round === panel.newsRound) panel.reading = false;
  }
}

function drawReport(panel, facts) {
  panel.writing = facts.summary.busy;
  if (Array.isArray(facts.needed)) panel.needed.draw(facts.needed, facts.unseen, facts.at);
  const shape = drawKey(facts);
  if (shape === panel.newsKey) return;
  panel.newsKey = shape;
  say(panel.newsHead, `Report: ${headline(facts.agents)}`);
  const ask = async (route, body) => { await readReport(panel, route, body); if (open === panel) refresh(panel); };
  panel.newsBody.replaceChildren(...reportNodes(facts, {
    onPick: id => tell('pick', { id }),
    onWrite: () => ask('/write'),
    onStop: () => ask('/stop'),
    onSeen: upto => ask('/seen', { upto }),
  }));
}

// Where a line of the list leads. The words of a message come from Bullpen and wait in the box until the user sends them.
function goTo(panel, { id, name, press }) {
  if (press.act === 'mail') return openMail();
  if (press.act !== 'fill') return tell(press.act === 'finds' ? 'show' : 'pick', { id, ...(press.act === 'finds' && { finds: true }) });
  kept.about = { id, words: `Your message will be about ${name}.` };
  drawAbout(panel);
  fill(panel, press.text);
}

const sentItems = panel => (panel.state?.turns ?? []).flatMap(t => t.messages);

function checkState(state) {
  if (!Array.isArray(state.turns) || !state.turns.every(t => Array.isArray(t.messages) && Array.isArray(t.choices))) throw new Error('Bullpen gave an answer this page does not know.');
}

export { fill as fillManager };
function fill(panel, words) {
  const typed = panel.box.value;
  if (typed.trim() && ![words, kept.filled].includes(typed)) kept.drafts.push(typed);
  panel.box.value = kept.ask = kept.filled = words;
  drawDraft(panel);
  panel.more.open = false;
  panel.problem.hidden = true;
  panel.box.focus();
  const blank = words.match(/\[[^\]]+\]/);
  if (blank) panel.box.setSelectionRange(blank.index, blank.index + blank[0].length);
}

function drawDraft(panel) { panel.draft.hidden = !kept.drafts.length; }

function drawAbout(panel) {
  panel.about.hidden = !kept.about;
  if (kept.about) say(panel.about.firstChild, kept.about.words.trim());
}

// The picked agent stays picked until something reached it, so that it also counts for the answer to a question.
function dropAboutOnceTold(panel, turns) {
  const { id, turn } = kept.about ?? {}, at = turns.findIndex(t => t.id === turn);
  if (at < 0 || !turns[at + 1]?.messages.some(m => m.id === id && ARRIVED.includes(m.result))) return;
  kept.about = null;
  drawAbout(panel);
}

function drawManager(panel) {
  const { state, body } = panel, busy = Boolean(state?.busy || panel.asking);
  const items = sentItems(panel), sending = items.some(m => UNSENT.includes(m.result) && !m.cancel);
  const pinned = body.scrollHeight - body.scrollTop - body.clientHeight < NEAR_END;
  const mood = panel.lost ? 'idle' : busy ? 'thinking' : sending ? 'talking' : 'idle';
  if (panel.early && !busy && !panel.lost) { panel.early = false; say(panel.problem, 'The manager is done. Your words are not sent yet: press Send.'); }
  const planning = Boolean(state?.planning);
  say(panel.thinking, planning ? 'The manager is planning the team. No window is open yet, and Stop still calls it off.' : 'The manager is thinking. This can take a minute or two.');
  say(panel.now, panel.lost ? 'Out of contact' : !state ? 'Opening the door' : { thinking: planning ? 'Planning the team' : 'Thinking', talking: 'Passing it on', idle: 'Ready' }[mood]);
  tell('manager', { mood });
  if (panel.photo) paintPhoto(panel, mood);
  const canStop = Boolean(state?.busy && !panel.lost), hadFocus = [panel.send, panel.stop].includes(panel.root.activeElement);
  panel.stop.hidden = !canStop;
  panel.send.hidden = canStop;
  panel.send.setAttribute('aria-disabled', String(busy));
  if (hadFocus) (canStop ? panel.stop : panel.send).focus({ preventScroll: true });
  if (!state) return;

  drawGoing(panel, state.going ?? []);
  dropAboutOnceTold(panel, state.turns);
  const canSum = !busy && !sending && state.replies > 0, newSum = canSum && !panel.sum.isConnected;
  say(panel.sum, isOver({ items }) ? 'Sum up the replies' : 'Sum up the replies so far');

  const nodes = state.turns.map((t, i) => turnNode(panel, t, !busy && i === state.turns.length - 1));
  announce(panel, state.turns);

  const fresh = state.turns.at(-1), isNew = fresh && panel.last !== fresh.id, from = freshFrom(state.turns, panel.last);
  panel.last = fresh?.id;
  panel.intro.hidden = nodes.length > 0;
  panel.more.hidden = !nodes.length;
  panel.news.open = kept.news ?? !nodes.length;
  panel.needed.node.open = kept.needed ?? !nodes.length;
  const failed = state.error && panel.shownError !== state.error;
  if (failed) drawFailure(panel);
  panel.shownError = state.error;
  place(body, [panel.intro, panel.news, ...(nodes.length && !canStop ? [panel.clear] : []), ...nodes, ...(canSum ? [panel.sum] : []), ...(state.error ? [panel.failure] : []), ...(busy && !panel.lost ? [panel.thinking] : [])]);
  if (failed) return panel.failure.scrollIntoView({ block: 'nearest' });
  if (!isNew) {
    if (pinned && (busy || sending || newSum)) body.scrollTop = body.scrollHeight;
    return;
  }
  // The user asked for these two, and they come in below replies that can fill the whole panel.
  if (!pinned && from === null && !['read', 'summary'].includes(fresh.kind)) return;
  const node = nodes[from ?? nodes.length - 1], last = nodes.at(-1);
  body.scrollTop = last.offsetTop + last.offsetHeight - node.offsetTop > body.clientHeight ? node.offsetTop - 8 : body.scrollHeight;
}

/** Where the user's newest unseen words are, or null. An answer without a model comes together with them. */
export function freshFrom(turns, seen) {
  const at = turns.findLastIndex(t => t.who === 'you');
  return at > turns.findIndex(t => t.id === seen) ? at : null;
}

export function goingWords({ what, in: left }) {
  if (left === null) return { words: `The ${what} is going on`, press: 'Stop it' };
  return { words: left > 0 ? `The ${what} starts in about ${left} ${left === 1 ? 'second' : 'seconds'}` : `The ${what} is starting`, press: 'Call it off' };
}

// What the user can stop with one press, however they type.
function drawGoing(panel, going) {
  panel.goings ??= new Map();
  panel.going.hidden = !going.length;
  place(panel.going, going.map(g => {
    let row = panel.goings.get(g.what);
    if (!row) {
      const words = el('p'), press = key('', () => act(panel, 'calloff', { what: g.what }));
      panel.goings.set(g.what, (row = { words, press, node: el('div', {}, words, press) }));
    }
    const { words, press } = goingWords(g);
    say(row.words, words);
    say(row.press, press);
    return row.node;
  }));
}

// Messages fly in the office only when they were seen to go out, not when an old chat is opened again.
function announce(panel, turns) {
  const out = turns.flatMap(t => t.messages.filter(m => m.result === 'sent' || m.result === 'queued').map(m => ({ id: m.id, key: `${t.id}|${m.id}` })));
  const fresh = out.filter(m => !kept.told.has(m.key));
  for (const m of fresh) kept.told.add(m.key);
  if (panel.met && fresh.length) {
    tell('message', { ids: fresh.map(m => m.id) });
    tell('arrived', { ids: fresh.map(m => m.id) });
  }
  const released = turns.filter(t => t.released?.length && !kept.told.has(t.id));
  for (const t of released) kept.told.add(t.id);
  if (panel.met && released.length) tell('crew', { ids: released.flatMap(t => t.released) });
  panel.met = true;
}

function drawFailure(panel) {
  const { turns, unanswered } = panel.state, asked = turns.findLast(t => t.who === 'you' && t.kind !== 'stop');
  if (unanswered) {
    const sent = turns.slice(turns.indexOf(asked)).flatMap(t => t.messages);
    const words = !sent.length ? '' : sent.some(m => ARRIVED.includes(m.result)) ? 'The messages above were sent. Only the answer to your question failed. ' : 'Only the answer to your question failed. What came of the messages stands above. ';
    panel.failure.replaceChildren(el('b', { textContent: 'Your question was not answered' }), el('p', { textContent: visible(words + panel.state.error) }), key('Try the answer again', () => act(panel, 'again')));
    return;
  }
  panel.failure.replaceChildren(el('b', { textContent: 'The manager did not finish' }), el('p', { textContent: visible(panel.state.error) }));
  if (!asked) return;
  panel.failure.append(key('Put my message back', () => {
    const id = kept.abouts.get(asked.id);
    if (id) kept.about = { id, words: `Your message will be about ${nameOf(id)}.` };
    drawAbout(panel);
    fill(panel, asked.text);
  }));
}

function paintPhoto(panel, mood) {
  if (panel.mood === mood) return;
  panel.mood = mood;
  const picture = portraitOf(mood), photo = panel.photo;
  photo.width = picture.width;
  photo.height = picture.height;
  photo.style.setProperty('--w', picture.width);
  photo.style.setProperty('--h', picture.height);
  photo.getContext('2d').drawImage(picture, 0, 0);
}

function turnNode(panel, turn, isLast) {
  let t = panel.turns.get(turn.id);
  if (!t) {
    const at = new Date(turn.at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
    const about = kept.abouts.get(turn.id);
    const words = el('p', { className: 'words' });
    const node = el('div', { className: `turn ${turn.who === 'you' ? 'you' : 'manager'}` },
      el('p', { className: 'title', textContent: visible(`${turn.who === 'you' ? 'You' : 'Manager'}, ${at}${about ? `, about ${nameOf(about)}` : ''}`) }), words);
    const choices = el('div', { className: 'stack gap' }, ...turn.choices.map(id => key(nameOf(id), () => pick(panel, id))));
    panel.turns.set(turn.id, (t = { node, words, choices }));
  }
  if (turn.who === 'you') say(t.words, turn.text); else write(t.words, turn.text);
  t.words.hidden = !turn.text;
  const byText = Map.groupBy(turn.messages, m => m.text);
  if (turn.project && cardOf) t.card ??= cardOf(turn.project, panel.root);
  // A question whether something may be stopped. See control/manager.py.
  const ask = turn.control?.ask;
  if (ask) t.sure ??= el('div', { className: 'row gap' }, key('Yes, do it', () => act(panel, 'sure', { ask, yes: true })), key('Leave it', () => act(panel, 'sure', { ask, yes: false })));
  place(t.node, [...[...t.node.children].slice(0, 2), ...(ask ? [t.sure] : []), ...(t.card ? [t.card] : []), ...[...byText].map(([text, items], i) => block(panel, turn.id, { at: i, title: toldWhat(items), text, items })), ...(isLast && turn.choices.length ? [t.choices] : [])]);
  return t.node;
}

async function sayTo(panel) {
  const typed = panel.box.value;
  if (panel.asking || (panel.state?.busy && !panel.lost)) {
    if (!typed.trim()) return;
    panel.early = true;
    say(panel.problem, 'Not sent yet. The manager is still busy with your last message. Your words stay here: send them when it is done, or press Stop first.');
    return hush(panel, typed);
  }
  const blank = typed.match(/\[(name|project)\]/), wrong = checkText(typed) || (blank && `Put the ${blank[1]} in the place of ${blank[0]} first.`), about = kept.about?.id;
  if (wrong) { say(panel.problem, wrong); panel.box.focus(); return; }
  await act(panel, 'say', about ? { text: typed, about } : { text: typed }, ({ turns }) => {
    if (about) rememberAbout(turns, about);
    if (kept.ask === typed) { kept.ask = ''; panel.box.value = ''; }
  });
}

// The server knows which words mean stop. Any others stay in the box.
async function hush(panel, typed) {
  await panel.doing;
  if (open !== panel) return;
  let state;
  try {
    state = await post('manager/hush', { text: typed }, ASK_MS);
    checkState(state);
  } catch (e) {
    if (open === panel) say(panel.problem, `${e.message} The manager may still go on. Press Stop.`);
    return;
  }
  if (open !== panel || !state.heard) return;
  panel.early = false;
  if (state.heard === 'stop' && kept.ask === typed) kept.ask = panel.box.value = '';
  say(panel.problem, state.heard === 'first' ? 'The manager stopped. Your words are not sent yet: press Send.' : '');
  panel.round++;
  panel.draw(state);
  refresh(panel);
}

function rememberAbout(turns, id) {
  const { id: turn } = turns.findLast(t => t.who === 'you');
  kept.abouts.set(turn, id);
  if (kept.about?.id === id) kept.about.turn = turn;
}

const pick = (panel, id) => act(panel, 'say', { text: PICKED, about: id }, ({ turns }) => rememberAbout(turns, id));
const sumUp = panel => act(panel, 'summary');

async function act(panel, route, body = {}, done = () => {}) {
  if (panel.asking) return;
  let over;
  panel.doing = new Promise(resolve => { over = resolve; });
  panel.asking = true;
  panel.round++;
  clearTimeout(panel.timer);
  say(panel.problem, '');
  // The button that was pressed is about to go, and the focus must not leave the panel with it.
  if (panel.root.activeElement?.matches('.body button')) panel.name.focus({ preventScroll: true });
  if (route !== 'stop') panel.draw();
  try {
    const state = await post(`manager/${route}`, body, ASK_MS);
    checkState(state);
    done(state);
    panel.state = state;
  } catch (e) {
    say(panel.problem, {
      say: e.nothingSent ? `Nothing was sent. ${e.message}` : `${e.message} The manager may have got it. Look above before you send it again.`,
      stop: `${e.message} Messages may still go out.`,
    }[route] ?? e.message);
  }
  panel.asking = false;
  over();
  if (open !== panel) return;
  await refresh(panel);
}

function startOver(panel) {
  const button = panel.clear;
  if (button.sure) return act(panel, 'reset', {}, () => panel.box.focus());
  button.sure = true;
  button.textContent = 'Clear this talk?';
  setTimeout(() => { button.sure = false; button.textContent = 'Start over'; }, CLEAR_MS);
}

// The loudspeaker -------------------------------------------------------------

function speakerPanel(panel) {
  panel.problem = alertLine();
  panel.box = messageBox({ label: 'Message to everyone', placeholder: 'Message to everyone', text: kept.shout,
    keep: text => { kept.shout = text; say(panel.problem, tooLong(text, limitFor(panel.agents ?? []))); }, send: () => shout(panel) });
  panel.send = key('Send', () => shout(panel), 'key main');
  panel.foot.append(panel.problem, panel.box, el('div', { className: 'row' }, panel.send));

  panel.picked = el('div', { className: 'told' });
  panel.head = el('summary');
  panel.list = el('div');
  panel.again = key('Check again', () => look(panel));
  panel.audience = el('details', { open: !listed(SHOUTS).length }, panel.head, panel.list, panel.again,
    el('p', { className: 'soft', textContent: 'A lead hears it once, with the names of its chudlings. Whoever is busy gets it when free.' }));
  panel.sum = key('Ask the manager to sum up the replies', () => sumUp(openManager()));

  panel.load = async () => { await watch(); panel.replies = (await post('manager/status', {}, ASK_MS)).replies; };
  panel.pending = () => unwatched().length > 0;
  panel.draw = () => drawSpeaker(panel);
  panel.draw();
  drawAudience(panel);
  focusBox(panel);
  look(panel);
  refresh(panel);
}

function drawSpeaker(panel) {
  const shouts = listed(SHOUTS), blocks = [];
  for (const id of shouts.toReversed()) {
    const result = kept.results.get(id);
    if (result) blocks.push(block(panel, id, { title: result.gone ?? tally(result.items), text: result.text, items: result.items, again: result.text }));
  }
  if (panel.only) {
    const { key, id, name } = panel.only;
    place(panel.picked, [panel.picked.firstChild, agentRow(panel, key, { id, name }, nameOf(id, name), {})]);
  }
  const items = shouts.flatMap(id => kept.results.get(id)?.items ?? []);
  place(panel.body, [...(panel.picked.firstChild ? [panel.picked] : []), ...blocks.slice(0, 1), ...(panel.replies > 0 ? [panel.sum] : []), panel.audience, ...blocks.slice(1)]);

  const stage = items.some(i => i.result === 'sending') ? 'sending' : isOver({ items }) ? 'over' : 'waiting';
  if (panel.stage && stage !== panel.stage && stage !== 'sending') look(panel);
  panel.stage = stage;
}

function drawAudience(panel) {
  const { agents } = panel, can = agents?.filter(a => a.can) ?? [], cannot = agents?.filter(a => !a.can) ?? [];
  say(panel.send, !agents ? 'Send' : can.length ? `Send to ${count(can.length)}` : 'Send');
  panel.send.setAttribute('aria-disabled', String(Boolean(panel.sending)));
  say(panel.head, !agents ? 'Who will hear it' : !can.length ? 'Only the manager can hear it now, for a new project' : `${count(can.length)} will hear it${cannot.length ? `, ${cannot.length} will be skipped` : ''}`);
  const shape = JSON.stringify(agents);
  if (!agents || shape === panel.listShape) return;
  panel.listShape = shape;
  const names = distinctNames(agents);
  const row = (a, words) => el('li', {}, el('b', { textContent: names.get(a.id) }), el('p', { className: 'soft', textContent: visible(words) }));
  panel.list.replaceChildren(
    ...(agents.length ? [] : [el('p', { textContent: 'There is nobody in the office.' })]),
    ...(can.length ? [el('ul', { className: 'out' }, ...can.map(a => row(a, `${KINDS[a.kind] ?? a.kind}, ${STATES[a.state] ?? a.state}${a.lead ? `. Through its lead, ${a.lead}` : ''}${a.later ? `. ${a.later}` : ''}`)))] : []),
    ...(cannot.length ? [el('h3', { className: 'gap', textContent: 'Will be skipped' }), el('ul', { className: 'out gap' }, ...cannot.map(a => row(a, a.why)))] : []));
}

// Agents become free and busy all the time, and the button promises a number. So this runs while the panel is open.
function look(panel, quiet = false) {
  if (panel.looking) { panel.lookAgain ||= !quiet; return panel.looking; }
  clearTimeout(panel.hearing);
  panel.looking = lookNow(panel, quiet).then(() => {
    panel.looking = null;
    if (open !== panel) return;
    if (panel.lookAgain) { panel.lookAgain = false; look(panel); } else hearSoon(panel);
  });
  return panel.looking;
}

function hearSoon(panel) {
  panel.hearing = setTimeout(() => { if (document.hidden || panel.sending || panel.stage === 'sending') hearSoon(panel); else look(panel, true); }, HEAR_MS);
}

async function lookNow(panel, quiet) {
  if (!quiet) {
    panel.again.setAttribute('aria-disabled', 'true');
    say(panel.again, 'Checking');
  }
  if (!panel.agents) panel.list.replaceChildren(el('p', { className: 'soft', textContent: 'Checking who can take a message' }));
  try {
    panel.agents = (await post('loudspeaker/audience', {}, LOOK_MS)).agents;
    drawAudience(panel);
  } catch (e) {
    panel.agents = panel.listShape = null;
    drawAudience(panel);
    panel.list.replaceChildren(el('p', { className: 'problem', textContent: visible(`The agents could not be checked. ${e.message}`) }));
    panel.audience.open = true;
  }
  panel.again.setAttribute('aria-disabled', 'false');
  say(panel.again, 'Check again');
}

const hearersOf = panel => panel.agents?.filter(a => a.can) ?? [];

// Why nothing goes out: more agents than the button said would hear it. With none at all the server decides, because
// the manager still takes a new project.
async function notNow(panel) {
  const seen = hearersOf(panel).length;
  await look(panel, true);
  const now = hearersOf(panel).length;
  if (!panel.agents) return 'Nothing was sent, because the agents could not be checked.';
  return now > seen ? `Nothing was sent yet. ${count(now)} can hear it now${seen ? `, not ${seen}` : ''}. Press Send again.` : '';
}

async function shout(panel) {
  if (panel.sending) return;
  const text = panel.box.value, wrong = checkText(text, limitFor(panel.agents ?? []));
  if (wrong) { say(panel.problem, wrong); panel.box.focus(); return; }
  panel.sending = true;
  panel.box.readOnly = true;
  drawAudience(panel);
  say(panel.problem, '');
  const reason = await notNow(panel);
  if (reason) say(panel.problem, reason);
  else await shoutNow(panel, text);
  panel.sending = false;
  panel.box.readOnly = false;
  drawAudience(panel);
  if (open === panel) refresh(panel);
}

async function shoutNow(panel, text, plain = false) {
  try {
    const ids = panel.agents && !hearersOf(panel).length ? [] : null;
    const { id, manager } = await post('loudspeaker/send', { ids, text, ...(plain && { plain }) }, ASK_MS);
    if (manager) { tookIt(text); return; }
    sentHere.add(id);
    remember(SHOUTS, [...listed(SHOUTS).filter(s => s !== id), id].slice(-MAX_SHOUTS));
    kept.shout = panel.box.value = '';
    panel.audience.open = false;
    panel.body.scrollTop = 0;
    tell('shout', { ids: hearersOf(panel).map(a => a.id) });
  } catch (e) {
    say(panel.problem, notSent(e));
  }
}

// The loudspeaker heard a wish for a new project, and only the manager got it.
function tookIt(text) {
  kept.shout = '';
  const panel = openManager(), words = el('p', { textContent: 'The manager took this as a new project. Nobody else heard it.' }), problem = alertLine();
  let hired = false;
  const everyone = key('Tell everyone instead', async () => {
    if (hired) return tellAll(text);
    say(problem, '');
    everyone.setAttribute('aria-disabled', 'true');
    say(everyone, 'Calling off the team');
    try {
      hired = await callOff(await wish()) === 'hired';
      if (!hired) return tellAll(text);
      say(words, 'The team was hired before it could be called off. "Stop the team" on its card closes its windows. Nobody else heard your message.');
    } catch (e) {
      say(problem, `Nobody else was told, because the team could not be called off. ${e.message}`);
    }
    everyone.setAttribute('aria-disabled', 'false');
    say(everyone, hired ? 'Tell everyone too' : 'Tell everyone instead');
  });
  // The wish is the last thing the manager was told, and stays known by its id when more is said.
  let asked = null;
  const wish = () => (asked ??= post('manager/status', {}, ASK_MS).then(({ turns }) => turns.findLast(t => t.who === 'you')?.id, e => { asked = null; throw e; }));
  wish().catch(() => {}); // A press of the button asks again and shows what is wrong.
  panel.foot.prepend(el('div', { className: 'item warn' }, words, problem, everyone));
}

async function tellAll(text) {
  const panel = openLoudspeaker();
  panel.box.value = kept.shout = text;
  panel.sending = panel.box.readOnly = true;
  await shoutNow(panel, text, true);
  panel.sending = panel.box.readOnly = false;
  if (open !== panel) return;
  drawAudience(panel);
  refresh(panel);
}

/** What became of a wish: "hired", "busy" while the manager works on it, or "over". */
export function fateOf({ turns, busy }, id) {
  const at = turns.findIndex(t => t.id === id);
  if (at < 0) return 'over';
  const next = turns.findIndex((t, i) => i > at && t.who === 'you'), mine = turns.slice(at, next < 0 ? undefined : next);
  return mine.some(t => t.project) ? 'hired' : busy && next < 0 ? 'busy' : 'over';
}

// Stop is only pressed while the manager works on this very wish, because otherwise it would call off something else.
async function callOff(id) {
  let state = await post('manager/status', {}, ASK_MS);
  if (fateOf(state, id) === 'busy') state = await post('manager/stop', {}, ASK_MS);
  for (const until = Date.now() + ASK_MS; fateOf(state, id) === 'busy';) {
    if (Date.now() > until) throw new Error('The manager has not stopped yet. Try again in a moment.');
    await new Promise(r => setTimeout(r, 500));
    state = await post('manager/status', {}, ASK_MS);
  }
  return fateOf(state, id);
}

// Messages and answers --------------------------------------------------------

// Answers to one agent, and the loudspeaker messages, are followed by their ids, so a reload keeps them.
const read = name => JSON.parse(sessionStorage.getItem(name) ?? 'null');
const remember = (name, value) => sessionStorage.setItem(name, JSON.stringify(value));
const listed = name => read(name) ?? [];
const threads = () => read(THREADS) ?? {};
const watched = () => [...listed(SHOUTS), ...Object.values(threads()).flat()];
// Sent from this page since it was opened. What an earlier page sent arrived long ago.
const sentHere = new Set();
const unwatched = () => watched().filter(id => !isOver(kept.results.get(id)));

async function watch() {
  await Promise.all(unwatched().map(async id => {
    try {
      const { text, items } = await post('loudspeaker/status', { id }, ASK_MS);
      kept.results.set(id, { text, items });
      const landed = sentHere.has(id) ? items.filter(i => ['sent', 'queued'].includes(i.result) && !kept.told.has(`${id}|${i.id}`)) : [];
      for (const i of landed) kept.told.add(`${id}|${i.id}`);
      if (landed.length) tell('arrived', { ids: landed.map(i => i.id) });
    } catch (e) {
      if (e.status !== 404) throw e;
      kept.results.set(id, { text: '', items: [], gone: e.message });
    }
  }));
  await meetOffice(watched().flatMap(id => kept.results.get(id)?.items ?? []).map(i => i.id));
}

// One text and what came of it for each agent. The nodes stay, so that a half-written answer does too.
function block(panel, id, { at = 0, title, text, items, again = '' }) {
  const where = `${id}#${at}`;
  let b = panel.blocks.get(where);
  if (!b) {
    b = { title: el('h3'), text: el('p', { className: 'words' }), list: el('div'), problem: alertLine() };
    b.drop = key('', async () => {
      b.drop.setAttribute('aria-disabled', 'true');
      say(b.problem, '');
      const gone = await Promise.allSettled(b.waiting.map(cancel => post('waiting/cancel', { id: cancel }, ASK_MS)));
      say(b.problem, gone.find(g => g.status === 'rejected')?.reason.message ?? '');
      b.drop.setAttribute('aria-disabled', 'false');
      if (open === panel) refresh(panel);
    });
    b.node = el('div', { className: 'told' }, b.title, b.text, b.drop, b.problem, b.list);
    panel.blocks.set(where, b);
  }
  say(b.title, title);
  say(b.text, text);
  b.text.hidden = !text;
  const names = distinctNames(items, mains());
  place(b.list, items.map(item => agentRow(panel, `${id}|${item.id}`, item, names.get(item.id), { again })));
  b.waiting = items.map(i => i.cancel).filter(Boolean);
  b.drop.hidden = b.waiting.length < 2;
  say(b.drop, `Cancel all ${b.waiting.length}`);
  return b.node;
}

function agentRow(panel, where, item, name, { again = '' }) {
  let row = panel.blocks.get(where);
  if (!row) panel.blocks.set(where, (row = newRow(panel, where, item.id)));
  const { tone, words } = item.result ? describe(item) : { tone: '', words: '' };
  row.node.className = `item ${tone}`;
  say(row.name, name);
  say(row.words, words);
  row.words.hidden = !words;
  write(row.reply, item.reply ?? '');
  row.reply.hidden = !item.reply;

  const sent = (threads()[where] ?? []).map(id => kept.results.get(id)).filter(Boolean);
  const shape = JSON.stringify(sent);
  if (shape !== row.shape) {
    row.shape = shape;
    row.thread.replaceChildren(...sent.map(({ text, items: [answer], gone }) => {
      if (gone) return el('div', {}, el('p', { className: 'problem', textContent: visible(gone) }));
      const parts = [el('p', { className: 'soft', textContent: 'You wrote' }), el('p', { className: 'you', textContent: visible(text) }), el('p', { className: 'soft', textContent: visible(describe(answer).words) })];
      if (answer.reply) parts.push(el('p', { className: 'words', textContent: visible(answer.reply) }));
      return el('div', {}, ...parts);
    }));
  }

  const last = sent.at(-1)?.items[0] ?? item, unsent = ['skipped', 'cancelled'].includes(last.result);
  row.again = unsent ? (sent.at(-1)?.text ?? again) : '';
  const isOpen = kept.backs.has(where), blocked = [...UNSENT, 'rejected'].includes(last.result);
  say(row.more, unsent || !last.result ? 'Write to it' : 'Answer back');
  row.more.hidden = isOpen || blocked;
  row.cancel = last.cancel;
  row.drop.hidden = !last.cancel;
  row.form.hidden = !isOpen;
  if (isOpen && row.box.value !== kept.backs.get(where)) row.box.value = kept.backs.get(where);
  row.box.setAttribute('aria-label', `Message to ${name}`);
  return row.node;
}

function newRow(panel, where, id) {
  const row = { name: el('b'), words: el('p', { className: 'soft' }), reply: el('p', { className: 'words' }), thread: el('div', { className: 'thread' }), problem: alertLine() };
  const send = async () => {
    const text = row.box.value, wrong = checkText(text, limitFor([{ id }]));
    if (row.sending) return;
    if (wrong) { say(row.problem, wrong); row.box.focus(); return; }
    row.sending = true;
    row.box.readOnly = true;
    row.send.setAttribute('aria-disabled', 'true');
    say(row.problem, '');
    try {
      const { id: message } = await post('loudspeaker/send', { ids: [id], text }, ASK_MS);
      sentHere.add(message);
      const all = threads();
      if (!all[where]?.includes(message)) remember(THREADS, { ...all, [where]: [...(all[where] ?? []), message] });
      kept.backs.delete(where);
      tell('message', { ids: [id] });
      if (open === panel) panel.name.focus({ preventScroll: true });
    } catch (e) {
      say(row.problem, notSent(e));
    }
    row.sending = false;
    row.box.readOnly = false;
    row.send.setAttribute('aria-disabled', 'false');
    if (open === panel) refresh(panel);
  };
  row.box = messageBox({ label: 'Message', text: '', keep: text => { kept.backs.set(where, text); say(row.problem, tooLong(text, limitFor([{ id }]))); }, send });
  row.send = key('Send', send, 'key main');
  row.more = key('Answer back', () => {
    kept.backs.set(where, row.again);
    row.box.value = row.again;
    row.more.hidden = true;
    row.form.hidden = false;
    row.box.focus();
    row.form.scrollIntoView({ block: 'nearest' });
  });
  row.drop = key('Cancel this message', async () => {
    try { await post('waiting/cancel', { id: row.cancel }, ASK_MS); } catch (e) { say(row.problem, e.message); }
    if (open === panel) refresh(panel);
  });
  const cancel = key('Cancel', () => {
    kept.backs.delete(where);
    row.form.hidden = true;
    row.more.hidden = false;
    row.more.focus();
  });
  row.form = el('div', { className: 'stack', hidden: true }, row.box, row.problem, el('div', { className: 'row' }, row.send, cancel));
  row.node = el('div', {}, row.name, row.words, row.reply, row.thread, row.drop, row.more, row.form);
  return row;
}

const notSent = e => (e.nothingSent ? `Nothing was sent. ${e.message}` : `${e.message} It may have been sent. Look at the terminal before you send it again.`);

// Who is who ------------------------------------------------------------------

const isMain = w => !w.parent && /^(claude|codex|codex-pid|opencode|ollama|far):/.test(w.id);
const mains = () => [...kept.office.values()].filter(isMain);

function nameOf(id, known) {
  const agent = kept.office.get(id) ?? (known && { id, name: known });
  return agent ? distinctNames([agent], mains()).get(id) : 'an agent that has left';
}

async function readOffice() {
  let state;
  try {
    const response = await fetch('/api/state', { signal: AbortSignal.timeout(ASK_MS) });
    if (!response.ok) throw new Error(`error ${response.status}`);
    state = await response.json();
  } catch (e) { throw new Error(`The names in the office could not be read (${e.message}).`); }
  kept.office = new Map(state.workers.map(({ id, name, parent }) => [id, { id, name, parent }]));
}

// Two sessions can have the same name, and then the page has to show which one is meant.
async function meetOffice(ids) {
  const unknown = ids.filter(id => !kept.office.has(id) && !kept.gone?.has(id));
  if (!unknown.length) return;
  await readOffice();
  kept.gone = new Set([...(kept.gone ?? []), ...unknown]);
}

// The main session to talk to about someone in the office, and what to tell the user about it.
async function leadOf(panel, worker) {
  try { await readOffice(); } catch (e) { say(panel.trouble, e.message); return { lead: null, words: e.message }; }
  let lead = kept.office.get(worker.id) ?? worker;
  for (const seen = new Set(); lead?.parent && !seen.has(lead.id);) { seen.add(lead.id); lead = kept.office.get(lead.parent); }
  if (worker.parent === 'manager') return { lead: null, words: `${worker.name} is a helper you released. Write to it in its own chat. It reports when it is back.` };
  if (worker.parent) {
    const words = `${worker.name} is a chudling. Its lead passes messages on.`;
    return lead && isMain(lead) ? { lead: { id: lead.id, name: nameOf(lead.id) }, words: `${words} Its lead is ${nameOf(lead.id)}.` } : { lead: null, words: `${words} Its lead is not in the office.` };
  }
  if (!kept.office.has(worker.id)) return { lead: null, words: `${worker.name} has left the office.` };
  return isMain(lead) ? { lead: { id: lead.id, name: nameOf(lead.id) }, words: '' } : { lead: null, words: `${worker.name} takes no messages.` };
}

// Shared ----------------------------------------------------------------------

export function describe(item) {
  const { result, message, reply, replyDone } = item;
  switch (result) {
    case 'waiting': return { tone: '', words: `Not sent yet${message ? `. ${message}` : ''}` };
    case 'sending': return { tone: '', words: 'Sending' };
    case 'cancelled': return { tone: 'warn', words: `Not sent. ${message}`.trim() };
    case 'queued': return { tone: '', words: message || 'Queued. It reads this next.' };
    case 'skipped':
    case 'rejected': return { tone: 'bad', words: `Skipped, nothing was sent. ${message}`.trim() };
    case 'unconfirmed': return { tone: 'warn', words: `Could not confirm that it arrived. ${message}`.trim() };
    case 'ready': return { tone: 'warn', words: message };
    case 'sent':
      if (!replyDone) return { tone: '', words: reply ? 'Got it and is still working. So far it said:' : 'Got it. No reply yet.' };
      return reply ? { tone: 'good', words: 'Replied' } : { tone: 'warn', words: `Got it, but there is no reply to show. ${message}`.trim() };
    default: throw new Error(`Unknown result: ${result}`);
  }
}

export function tally(items) {
  const n = check => items.filter(check).length;
  const parts = [
    [n(i => UNSENT.includes(i.result) && !i.cancel), 'sending'],
    [n(i => i.result === 'waiting' && i.cancel), 'waiting until free'],
    [n(i => i.result === 'sent' && i.replyDone && i.reply), 'replied'],
    [n(i => i.result === 'sent' && !i.replyDone), 'yet to reply'],
    [n(i => i.result === 'sent' && i.replyDone && !i.reply), 'without a reply'],
    [n(i => i.result === 'queued'), 'queued'],
    [n(i => i.result === 'ready'), 'for you to paste'],
    [n(i => i.result === 'unconfirmed'), 'not confirmed'],
    [n(i => i.result === 'skipped' || i.result === 'rejected'), 'skipped'],
    [n(i => i.result === 'cancelled'), 'stopped'],
  ];
  return parts.filter(([many]) => many).map(([many, what]) => `${many} ${what}`).join(', ');
}

export function toldWhat(items) {
  const told = items.filter(i => i.result === 'sent' || i.result === 'queued').length;
  if (items.some(i => UNSENT.includes(i.result) && !i.cancel)) return `Telling ${count(items.length)}`;
  const later = items.filter(i => i.result === 'waiting').length;
  if (later) return `${told ? `Told ${told} of ${count(items.length)}, ` : ''}${told ? later : count(later)} will hear it when free`;
  return told ? `Told ${told === items.length ? count(told) : `${told} of ${count(items.length)}`}` : items.some(i => i.result === 'ready') ? 'Ready for you to paste' : items.some(i => i.result === 'unconfirmed') ? 'Told nobody for certain' : 'Told nobody';
}

export function isOver(result) {
  return Boolean(result) && result.items.every(i => i.replyDone);
}

export function checkText(text, limit = MAX_TEXT) {
  return text.trim() ? tooLong(text, limit) : 'Write a message first.';
}

function tooLong(text, limit) {
  if (text.length <= limit) return '';
  const why = limit === MAX_CLAUDE_TEXT ? `Bullpen can type at most ${limit} into Claude Code at once.` : `The limit is ${limit}.`;
  return `This is ${text.length} characters long. ${why}`;
}

export const limitFor = agents => (agents.some(a => /^claude(-sub)?:/.test(a.id)) ? MAX_CLAUDE_TEXT : MAX_TEXT);

export function distinctNames(agents, others = []) {
  const all = new Map([...others, ...agents].map(a => [a.id, a])), byName = Map.groupBy(all.values(), a => a.name);
  return new Map(agents.map(a => {
    const same = byName.get(a.name).map(b => b.id.replace(/\W/g, ''));
    let long = 4;
    while (new Set(same.map(id => id.slice(-long))).size < same.length && long < 100) long++;
    return [a.id, visible(same.length > 1 ? `${a.name} (id ends in ${a.id.replace(/\W/g, '').slice(-long)})` : a.name)];
  }));
}

export { alertLine, dock, el, key, place, post, refresh, say, tell };
export function closeTitled(title) { if (open?.title === title) close(); }

// Characters that hide or reorder text could make a message or a name read differently from what it is.
export function visible(text) {
  return text.replace(/(?![\n\t\u200c\u200d])[\p{Cc}\p{Cf}]/gu, '\u{fffd}');
}

/** A canvas that shows such characters too, wherever its text comes from. */
export function readable(context) {
  const write = context.fillText.bind(context), measure = context.measureText.bind(context);
  context.fillText = (text, ...where) => write(visible(text), ...where);
  context.measureText = text => measure(visible(text));
  return context;
}

const count = n => (n === 1 ? '1 agent' : `${n} agents`);

async function post(route, body, ms) {
  let response, answer;
  try {
    response = await fetch(`/api/${route}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Bullpen': '1', 'X-Bullpen-Token': pass },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(ms),
    });
    answer = await response.json();
  } catch (e) {
    throw new Error(e.name === 'TimeoutError' ? 'Bullpen did not answer in time.' : 'Bullpen could not be reached.');
  }
  if (response.ok && answer?.result === 'ok') return answer;
  const error = new Error(answer?.message || `Bullpen answered with error ${response.status}.`);
  error.status = response.status;
  error.nothingSent = answer?.result === 'rejected';
  throw error;
}

function messageBox({ label, placeholder = '', text, keep, send }) {
  const box = el('textarea', { value: text, rows: 2, placeholder });
  box.setAttribute('aria-label', label);
  box.addEventListener('input', () => keep(box.value));
  box.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.shiftKey || e.isComposing) return;
    e.preventDefault();
    if (!e.repeat) send();
  });
  return box;
}

// Without a mouse, focusing the box would raise the keyboard over the panel.
function focusBox(panel) {
  if (!matchMedia('(pointer: coarse)').matches) panel.box.focus({ preventScroll: true });
}

function key(textContent, act, className = 'key') {
  const button = el('button', { type: 'button', className, textContent });
  // Holding Enter presses again and again, and the second press can answer a question that nobody has read yet.
  button.addEventListener('keydown', e => { if (e.repeat && e.key === 'Enter') e.preventDefault(); });
  // The second click of a double click may land on whatever has just taken this button's place.
  button.addEventListener('click', e => { if (e.detail <= 1 && button.getAttribute('aria-disabled') !== 'true') act(); });
  return button;
}

function alertLine() {
  const line = el('p', { className: 'problem', hidden: true });
  line.setAttribute('role', 'alert');
  return line;
}

function say(node, text) {
  const shown = visible(text);
  if (node.textContent !== shown) node.textContent = shown;
  if (node.getAttribute('role') === 'alert') node.hidden = !text;
}

// What an agent or a model wrote, with the little Markdown they use. It only ever becomes text.
function write(node, text) {
  if (node.written === text) return;
  node.written = text;
  node.replaceChildren(...pieces(visible(text)));
}

function place(parent, nodes) {
  const keep = new Set(nodes);
  for (const n of [...parent.childNodes]) if (!keep.has(n)) n.remove();
  let at = parent.firstChild;
  for (const n of nodes) { if (n === at) at = at.nextSibling; else parent.insertBefore(n, at); }
}

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}
