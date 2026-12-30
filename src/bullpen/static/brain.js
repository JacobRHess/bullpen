// The brain view: the conversation with one agent, and behind two tabs every step it took and the facts about it.
import { claimToken, openAnswer } from './answer.js';
import { make, place, put } from './dom.js';
import { closeTalk, openTalk, startTalk, talkBox, talkTail, tellStory, updateTalk, urgent } from './talk.js';
import { hearer } from './family.js';
import { keep, kept } from './keep.js';
import { Mind } from './mind.js';
import { ONLY_TO_LOOK, mayAct, post } from './post.js';
import { readable, told } from './readable.js';
import { Tail } from './scroll.js';
import { lostWords } from './status.js';

const POLL_MS = 1500, FAR_MS = 700, GIVE_UP_MS = 15e3, PATIENCE_MS = 300, SHORT = 400, LONG = 700;
const TITLES = { told: 'Was told', thought: 'Thought', said: 'Said' };
const CLOSED = 'This one saves nothing that can be read here.', LEFT = 'It has left the office.', READING = 'Reading its brain';

const box = document.getElementById('brain');
const button = (cls, label, act, spoken) => { const b = make('button', cls, label); b.addEventListener('click', act); if (spoken) b.setAttribute('aria-label', spoken); return b; };
const back = button('key', 'Previous', () => walk(-1), 'Previous agent'), on = button('key', 'Next', () => walk(1), 'Next agent');
const needs = button('key needs', '', () => travel(0)), shut = button('key shut', 'Close', () => leave());
const file = button('key file', 'Memorize and close', () => { filer.ask(current).finally(dress); dress(); });
file.title = 'Save its transcript and a handoff to a folder';
const photo = document.createElement('canvas'), name = make('h2');
const now = make('span', 'now'), trouble = make('p', 'trouble'), since = make('span', 'since'), memory = make('p', 'memory'), filed = make('p', 'memory');
const about = make('div', 'view about'), feed = make('div', 'feed'), tail = new Tail(feed);
let current = null, visit = 0, timer = 0, slow = 0, seen = '', last = null, walking = false, arriving = null, words = { workers: [] };
let travel = null, leave = null, filer = null, token = null;

// null on a page that may only look.
export const claimed = claimToken();
claimed.then((t) => { token = t; }, () => {}); // the chat says why
// Subagents have no terminal, and only Claude Code and Codex terminals can be read.
const hasTerminal = (w) => !w.parent && (/^(claude|codex|codex-pid):/.test(w.id) || Boolean(w.door && /^far:[^:]+:claude:/.test(w.id)));
const terminal = () => openAnswer(current, { token });
const answer = button('key reply', 'Answer it', terminal), look = button('key', 'Show its terminal', terminal);
const consult = button('key', 'Ask the manager about it', () => dispatchEvent(new CustomEvent('bullpen-ask', { detail: { what: 'manager', worker: current } })));

// The rare things. office.js puts the button for the map in here.
const local = button('key', 'All conversations and its role', () => dispatchEvent(new CustomEvent('bullpen-locals', { detail: { model: current.id.includes('ollama:') ? current.id : null } })));
const menu = make('nav', 'menu', make('div', 'pair', back, on), look, local, consult, file), more = button('key more', 'More', () => showMenu(menu.hidden));
menu.id = 'brain-menu';
menu.setAttribute('aria-label', 'More');
more.setAttribute('aria-controls', menu.id);
function showMenu(open) {
  menu.hidden = !open;
  more.setAttribute('aria-expanded', String(open));
}
showMenu(false);
// Closed before the button does its work, so that a window it opens gives the focus back to one that is still there.
menu.addEventListener('click', (e) => {
  if (!e.target.closest('button') || e.target.closest('.pair')) return;
  showMenu(false);
  more.focus({ preventScroll: true });
}, true);
document.addEventListener('pointerdown', (e) => { if (!menu.hidden && !menu.contains(e.target) && !more.contains(e.target)) showMenu(false); });
box.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || menu.hidden) return;
  e.stopPropagation();
  showMenu(false);
  more.focus({ preventScroll: true });
});

// Going through the agents keeps the tab. Everybody else is opened at the conversation.
function walk(step) { walking = true; travel(step); walking = false; }

const TABS = { chat: 'Chat', did: 'What it did', about: 'Details' };
const tabs = Object.fromEntries(Object.entries(TABS).map(([id, words]) => [id, button(`key tab to-${id}`, words, () => showTab(id))]));
function showTab(id) {
  box.dataset.tab = id;
  for (const [key, b] of Object.entries(tabs)) b.setAttribute('aria-pressed', String(key === id));
}

const mind = new Mind(jumpTo);

// How much of it to show: a story in plain sentences, or every step. Remembered.
const STYLE = 'bullpen-every-step';
let plainly = kept(STYLE) !== '1';
const every = button('key', '', () => {
  plainly = !plainly;
  keep(STYLE, plainly ? '0' : '1');
  dressTools();
  if (last) { feed.replaceChildren(); paint(last); tail.toEnd(); }
});
const PARTS = [['doing', 'What it is doing'], ['why', 'Why'], ['next', 'What comes next'], ['trouble', 'What went wrong'], ['needs_you', 'What it needs from you']];
const EXPLAIN_MS = 100e3;
const explain = button('key', '', () => explainIt()), meaning = make('div', 'meaning'), tools = make('div', 'tools', explain, every);
explain.title = 'Claude reads its latest steps and says in everyday words what is going on. Uses a little of your Claude plan.';
meaning.setAttribute('role', 'status');
const explained = new Map();

async function explainIt() {
  const { id } = current;
  if (explained.get(id)?.busy) return;
  explained.set(id, { busy: true });
  dressTools();
  try {
    if (!mayAct()) throw new Error(ONLY_TO_LOOK);
    explained.set(id, { words: await post('api/explain', { id }, EXPLAIN_MS) });
  } catch (error) { explained.set(id, { problem: error.message }); }
  if (current) steady(dressTools);
}

const hide = () => button('key', 'Hide', () => { explained.delete(current.id); steady(dressTools); explain.focus({ preventScroll: true }); });

function dressTools() {
  const known = explained.get(current?.id), { words: said, problem, busy } = known ?? {};
  put(every, plainly ? 'Show every step' : 'Tell it as a story');
  put(explain, busy ? 'Reading and explaining' : said ? 'Explain it again' : 'Explain it in plain words');
  explain.setAttribute('aria-disabled', String(Boolean(busy)));
  tools.hidden = !last?.steps?.length;
  meaning.hidden = !said && !problem;
  if (meaning.known === known) return;
  meaning.known = known;
  meaning.replaceChildren(...(problem ? [hide(), make('p', 'problem', problem)] : said ? [
    hide(),
    ...PARTS.filter(([k]) => said[k]).map(([k, title]) => make('p', k, make('b', '', title), said[k])),
    make('small', '', `Written by Claude at ${clock(said.at)} from its latest steps. It can be wrong.`)] : []));
}

name.id = 'brain-name';
box.setAttribute('aria-labelledby', name.id);
trouble.setAttribute('role', 'alert');
feed.tabIndex = 0;
feed.setAttribute('role', 'log');
feed.setAttribute('aria-live', 'off');
feed.setAttribute('aria-label', 'What it was told, thought, said and did');
const choose = make('div', 'tabs', ...Object.values(tabs), needs);
choose.setAttribute('role', 'group');
choose.setAttribute('aria-label', 'What to show');
box.append(make('div', 'who', make('div', 'photo', photo), make('div', 'names', name, make('p', 'state', now, since)), more, menu, shut), choose, trouble, filed,
  make('div', 'view did', mind.box, tools, meaning, feed, make('div', 'to-latest', tail.jump)), about, talkBox);
urgent.append(answer);
showTab('chat');

startTalk({ claimed, prose: (text) => make('div', 'body read', ...readable(text)) });

function jumpTo(key) {
  const [outer, inner] = key.split(/\|(?=\d+$)/), whole = [...feed.children].find((n) => n.dataset.key === outer);
  const step = inner === undefined ? whole : whole?.querySelector(`[data-inner='${inner}']`);
  if (!step) return;
  if (inner !== undefined) whole.querySelector('details').open = true;
  step.tabIndex = -1;
  step.focus({ preventScroll: true });
  step.scrollIntoView({ block: 'center' });
  step.classList.remove('lit');
  void step.offsetWidth; // so that a second press lights it up again
  step.classList.add('lit');
  tail.look();
}

// Whatever the heading does, the words being read stay where they are.
const steady = (change) => tail.change(() => talkTail.change(change));

const lines = (n) => (n === 1 ? '1 line' : `${n.toLocaleString()} lines`);
function clock(at) {
  if (!at) return '';
  const d = new Date(at), time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit', second: '2-digit' });
  return d.toDateString() === new Date().toDateString() ? time : `${d.toLocaleDateString([], { month: 'short', day: 'numeric' })}, ${time}`;
}
function long(ms) {
  const m = Math.floor(ms / 60e3);
  return m < 1 ? 'less than a minute' : m < 60 ? `${m} min` : m < 1440 ? `${Math.floor(m / 60)} h ${m % 60} min` : m < 2880 ? '1 day' : `${Math.floor(m / 1440)} days`;
}

function fold(part, title, text) {
  const d = make('details', '', make('summary', '', title), make('pre', '', text));
  d.dataset.part = part;
  return d;
}

function link(url, ...content) {
  const a = make('a', '', ...content);
  Object.assign(a, { href: url, target: '_blank', rel: 'noopener' });
  return a;
}

function outcome(step) {
  if (step.running) return [];
  const came = lines(step.result_lines);
  if (step.reason) return [make('pre', '', step.reason), ...(step.reason.trim() === step.result.trim() ? [] : [fold('result', `Everything that came back, ${came}`, step.result)])];
  if (step.result) return step.failed || !['Edit', 'Write'].includes(step.tool) ? [fold('result', `What came back, ${came}`, step.result)] : [];
  return step.result === null ? [] : [make('div', 'quiet', 'Finished, nothing came back')];
}

function did(step) {
  const parts = [];
  if (['Read', 'WebFetch', 'WebSearch', 'Edit'].includes(step.tool)) parts.push(make('div', 'plain', step.text));
  else if (step.text) parts.push(step.text.length < SHORT ? make('pre', '', step.text) : fold('ran', 'Show what it ran', step.text));
  if (step.before !== undefined) parts.push(make('div', 'quiet', step.every ? 'Before, every match' : 'Before'), make('pre', 'before', step.before), make('div', 'quiet', 'After'), make('pre', 'after', step.after));
  return [...parts, ...outcome(step)];
}

function made(step) {
  const pictures = step.pictures.map((url, i) => {
    const img = make('img');
    Object.assign(img, { alt: `Picture ${i + 1}, opens full size`, src: url });
    return link(`${url}&full=1`, img);
  });
  return [...(pictures.length ? [make('div', 'pictures', ...pictures)] : []), ...(step.result ? [make('pre', '', step.result)] : []), ...(step.text ? [fold('asked', 'The words in its workflow', step.text)] : []), ...(step.usable && token ? [useWorkflow(step.id)] : [])];
}

// The workflow of a finished picture is what the manager makes new ones with.
function useWorkflow(job) {
  const note = make('span', 'quiet'), b = button('key', 'Use this workflow', async () => {
    b.disabled = true;
    put(note, '');
    try {
      const { name } = await post('/api/pictures/choose', { id: current.id, job });
      put(note, `New pictures use ${name}.`);
    } catch (e) {
      put(note, e.message);
    }
    b.disabled = false;
  });
  b.title = 'New pictures that you ask for are made like this one, with your own words';
  return make('div', 'choose', b, note);
}

function render(step) {
  if (step.kind === 'note') return make('div', 'step quiet', step.text);
  const title = TITLES[step.kind] ?? `${step.title}${step.outcome ? `, ${step.outcome}` : ''}`, when = make('time', '', clock(step.at));
  if (step.mused !== undefined) {
    const first = make('i', '', 'thought first, ');
    if (step.mused) first.title = `${step.mused.toLocaleString()} tokens`;
    when.prepend(first);
  }
  const s = make('article', `step ${step.kind}${step.failed ? ' failed' : ''}${step.running ? ' running' : ''}`, make('div', 'title', make('span', '', title), when));
  s.setAttribute('aria-label', title);
  s.append(...(step.kind === 'told' ? [make('div', 'body read', step.text)] : step.kind === 'made' ? made(step) : step.kind === 'did' ? did(step) : [make('div', 'body read', ...readable(step.text))]));
  return s;
}

// Several things it did in a row, told in one sentence. Opened, it shows each of them.
function renderGroup(steps) {
  const failed = steps.filter((s) => s.failed).length, body = make('div', 'inner');
  steps.forEach((s, i) => {
    const one = render(s);
    one.dataset.inner = i;
    for (const d of one.querySelectorAll('details')) d.dataset.part = `s${i}${d.dataset.part}`;
    body.append(one);
  });
  const d = make('details', '', make('summary', '', make('span', '', told(steps)), make('time', '', clock(steps.at(-1).at))), body);
  d.dataset.part = 'group';
  return make('article', `step group${failed ? ' some-failed' : ''}`, d);
}

const stepKey = (step) => step.id || `${step.at}${step.kind}${step.title || ''}`;

// What the feed should show, as [key, whatever it is made from, how to make it].
function entries(data) {
  const out = [];
  if (data.more) out.push(['more', '', () => make('div', 'step quiet', 'Earlier steps are not shown')]);
  if (data.assignment) out.push(['orders', data.assignment, () => make('article', 'step told', fold('orders', 'Its orders', data.assignment))]);
  let mused = null;
  if (data.workflow !== undefined) {
    const { name, wrong } = data.workflow ?? {}, words = wrong || (name ? `New pictures use this workflow: ${name}` : 'To have the manager make pictures, press "Use this workflow" under one you like.');
    out.push(['workflow', words, () => make('div', 'step quiet', words)]);
  }
  for (const step of data.steps) {
    if (step.kind === 'thought' && !step.text) { mused = step; continue; }
    const item = mused && step.kind !== 'note' ? { ...step, mused: mused.tokens || 0 } : step;
    mused = null;
    const key = stepKey(step), group = out.at(-1);
    if (plainly && step.kind === 'did' && !step.running) {
      if (group?.steps) group.steps.push(item);
      else out.push(Object.assign([key, null, null], { steps: [item] }));
      continue;
    }
    out.push([key, item, () => render(item)]);
  }
  if (mused) {
    const text = current.state === 'working' && !current.stale && !data.left ? 'Thinking' : 'Thought privately';
    out.push(['thinking', text, () => make('div', 'step quiet', text)]);
  }
  for (const g of out) if (g.steps) { g[1] = g.steps; g[2] = () => renderGroup(g.steps); }
  if (!data.steps.length) out.push(['empty', '', () => make('p', 'empty', 'Nothing yet.')]);
  if (data.link) out.push(['link', data.link.url, () => { const a = link(data.link.url, data.link.name); a.className = 'key open'; return a; }]);
  return out;
}

// The conversation -----------------------------------------------------------

const brief = (at) => clock(at).replace(/:\d\d(?=\s|$)/, '');

function toldBubble(text, at, from) {
  const body = make('div', 'body read', text), bubble = make('div', 'talk-you', make('div', 'talk-who', from, make('time', '', brief(at))), body);
  if (text.length > LONG) {
    body.classList.add('cut');
    bubble.append(button('talk-act', 'Show all', (e) => put(e.target, body.classList.toggle('cut') ? 'Show all' : 'Show less')));
  }
  return make('article', 'talk-message', bubble);
}

function saidBubble(step) {
  const words = make('div', 'talk-it', make('div', 'body read', ...readable(step.text)));
  words.title = clock(step.at);
  return make('article', 'talk-message', words);
}

function deedLine(steps) {
  const b = button(`talk-did${steps.some((s) => s.failed) ? ' some-failed' : ''}`, told(steps), () => { showTab('did'); jumpTo(places.get(stepKey(steps[0]))); });
  b.title = 'Show these steps';
  return b;
}

// Where the feed has each step, for the lines in the conversation that lead there.
let places = new Map();

/** What was told and said, with one line for all that was done in between. */
function story(data) {
  if (!data.steps) return [{ key: 'closed', idle: true, data: CLOSED, build: () => make('p', 'empty', CLOSED) }];
  // A released helper is told nothing by anybody but the user.
  const by = !current.parent || current.parent === 'manager' ? 'You' : 'Its lead';
  const out = [], times = new Map(), from = !current.parent ? 'You' : current.parent === 'manager' ? 'Its task' : 'Its lead';
  const add = (key, about, build, more) => {
    const nth = times.get(key) || 0;
    times.set(key, nth + 1);
    out.push({ key: `${key}#${nth}`, data: about, build, ...more });
  };
  let done = [];
  const flush = () => { const steps = done; done = []; if (steps.length) add(stepKey(steps[0]), [told(steps), steps.length], () => deedLine(steps)); };
  if (data.more) add('more', '', () => make('p', 'talk-note calm', 'Earlier steps are not shown'));
  if (data.assignment) add('orders', data.assignment, () => toldBubble(data.assignment, null, 'Its orders'));
  else if (data.task && (current.parent === 'manager' || !data.steps.some((s) => s.kind === 'told'))) add('task', data.task, () => toldBubble(data.task, null, from));
  for (const step of data.steps) {
    const at = new Date(step.at).getTime();
    if (step.kind === 'did') { if (!step.running) done.push(step); continue; }
    if (step.kind === 'thought') continue;
    flush();
    if (step.kind === 'told') add(stepKey(step), [step.text, by], () => toldBubble(step.text, step.at, by), { at, told: step.text });
    else if (step.kind === 'said') add(stepKey(step), step.text, () => saidBubble(step), { at, said: step.text });
    else if (step.kind === 'note') add(stepKey(step), step.text, () => make('p', 'talk-note calm', step.text), { at });
    else add(stepKey(step), step, () => render(step), { at });
  }
  flush();
  if (isLive(data) && current.state === 'working') {
    const words = data.steps.findLast((s) => s.running && s.kind === 'did')?.title ?? 'Working';
    add('live', words, () => make('p', 'talk-live', words), { live: true });
  }
  return out.length ? out : [{ key: 'none', idle: true, data: '', build: () => make('p', 'empty', 'Nothing yet.') }];
}

// Every step -----------------------------------------------------------------

// A step that has not changed keeps its element, so open folds, scrolling and selected text survive.
function paint(data) {
  tabs.did.hidden = !data.steps;
  if (!data.steps) {
    mind.clear();
    feed.replaceChildren();
    if (box.dataset.tab === 'did') showTab('chat');
    tellStory(current.id, story(data));
    return;
  }
  const had = new Map([...feed.children].map((n) => [n.dataset.key, n])), times = new Map(), trail = [];
  const nodes = entries(data).map(([name, item, build]) => {
    const nth = times.get(name) || 0, key = `${name}#${nth}`, body = JSON.stringify(item), old = had.get(key);
    times.set(name, nth + 1);
    if (Array.isArray(item)) item.forEach((step, i) => trail.push({ key: `${key}|${i}`, step }));
    else trail.push({ key, step: item === 'Thinking' ? { kind: 'thought', sort: 'think' } : item });
    if (old?.body === body) return old;
    const n = build();
    n.dataset.key = key;
    n.body = body;
    if (old) for (const d of n.querySelectorAll('details')) d.open = Boolean(old.querySelector(`details[open][data-part=${d.dataset.part}]`));
    return n;
  });
  places = new Map(trail.map(({ key, step }) => [stepKey(step), key]));
  const focused = feed.contains(document.activeElement) ? document.activeElement.closest('details') : null, focusedKey = focused?.closest('[data-key]').dataset.key;
  tail.change(() => {
    place(feed, nodes);
    mind.show(trail, isLive(data));
    dressTools();
  });
  if (focused && !focused.isConnected) nodes.find((n) => n.dataset.key === focusedKey)?.querySelector(`details[data-part=${focused.dataset.part}] summary`)?.focus({ preventScroll: true });
  tellStory(current.id, story(data));
}

const isLive = (data) => !data?.left && !current.stale && ['working', 'waiting'].includes(current.state);

function heading(data) {
  put(memory, data?.context ? `Holding ${data.context.toLocaleString()} tokens in mind` : '');
  const steps = (data?.steps || []).filter((s) => s.at), ms = (at) => new Date(at).getTime();
  const running = steps.filter((s) => s.running).reduce((a, b) => (a && ms(a.at) <= ms(b.at) ? a : b), null);
  let line = '';
  if (isLive(data) && running) line = `${running === steps.at(-1) ? 'Running' : `${running.title}, running`} for ${long(Date.now() - ms(running.at))}`;
  else if (isLive(data) && steps.length) line = `Last step ${long(Date.now() - Math.max(...steps.map((s) => ms(s.ended || s.at))))} ago`;
  put(since, line && `, ${line[0].toLowerCase()}${line.slice(1)}`);
  since.title = line;
}

const stopped = (data) => ({ ...data, left: true, steps: data.steps?.map((s) => (s.running ? { ...s, running: false, outcome: 'did not finish' } : s)) ?? null });

async function ask() {
  const r = await fetch(`api/brain?id=${encodeURIComponent(current.id)}`, { signal: AbortSignal.timeout(GIVE_UP_MS) });
  const text = await r.text();
  if (r.status === 404) return { left: true };
  return r.ok ? { text } : { message: `Can't read its brain. ${text}` };
}

function show({ text, left }) {
  const key = `${current.state}${current.stale ?? ''}${text}`;
  if (text !== undefined && key !== seen) {
    const data = JSON.parse(text);
    last = data.left ? stopped(data) : data;
    paint(last);
    seen = key;
  } else if (left && last && !last.left) {
    seen = '';
    last = stopped(last);
    paint(last);
  }
}

async function poll(mine) {
  let answer;
  try {
    answer = await ask();
  } catch (e) {
    answer = { message: e.name === 'TimeoutError' ? 'The bullpen server is slow to answer. Still trying.' : lostWords(mayAct()) };
  }
  if (mine !== visit) return;
  clearTimeout(slow);
  arriving?.();
  let message = answer.message ?? '';
  if (message && !last) tellStory(current.id, []);
  try {
    show(answer);
  } catch (e) {
    console.error('Showing a brain failed', e);
    message = `Can't show its brain. ${e.message}`;
  }
  steady(() => { put(trouble, message || (answer.left || last?.left ? LEFT : '')); heading(last); });
  // What is at work on another computer has come a longer way already.
  timer = setTimeout(() => poll(mine), current.place && current.state === 'working' ? FAR_MS : POLL_MS);
}

function dress() {
  put(name, current.name);
  name.title = current.name;
  put(now, [words.status, current.detail.role].filter(Boolean).join('. '));
  now.title = words.status;
  now.classList.toggle('waiting', current.state === 'waiting');
  put(needs, `${words.others} need${words.others === 1 ? 's' : ''} you`);
  needs.hidden = !words.others;
  const left = Boolean(last?.left);
  const shows = token && !left && hasTerminal(current), asks = current.state === 'waiting';
  answer.hidden = !shows || !asks;
  look.hidden = !shows || asks;
  local.hidden = !token || left || current.kind !== 'ollama';
  consult.hidden = !token || left || !hearer(current, words.workers);
  const { ready, news } = filer.about(current);
  file.hidden = !ready || Boolean(last?.left);
  dressTools();
  put(filed, news);
}

/**
 * portrait(worker) returns a canvas of the character. facts is an element the caller keeps up to date.
 * go(step) opens the previous (-1) or next (1) agent, or one that needs the user (0).
 */
export function openBrain(worker, status, { portrait, facts, go, onClose, others, workers, memorizer }) {
  clearTimeout(timer);
  clearTimeout(slow);
  const switching = Boolean(current);
  Object.assign(box, { hidden: false });
  document.body.classList.add('thinking');
  if (!walking) { showTab('chat'); showMenu(false); }
  current = worker;
  seen = '';
  last = null;
  [travel, leave, filer] = [go, onClose, memorizer];
  // The one being read stays on screen until the next one's first answer, so that switching does not flicker.
  arriving = () => {
    arriving = null;
    mind.clear();
    feed.replaceChildren();
    tail.toEnd();
    tabs.did.hidden = false;
    about.replaceChildren(facts, memory);
    const picture = portrait(worker);
    photo.width = picture.width;
    photo.height = picture.height;
    photo.getContext('2d').drawImage(picture, 0, 0);
    put(trouble, '');
    heading(null);
    dress();
  };
  if (!switching) arriving();
  slow = setTimeout(() => { arriving?.(); tellStory(current.id, [{ key: 'reading', idle: true, data: '', build: () => make('p', 'empty', READING) }]); }, PATIENCE_MS);
  updateBrain(worker, status, others, workers);
  openTalk(worker);
  if (!document.activeElement?.getClientRects().length || document.activeElement === document.body) shut.focus();
  poll(++visit);
}

/** others is how many other agents need the user. */
export function updateBrain(worker, status, others, workers) {
  if (worker.id !== current?.id) return;
  current = worker;
  updateTalk(worker);
  words = { status, others, workers };
  if (!arriving) steady(dress);
}

export function closeBrain() {
  clearTimeout(timer);
  clearTimeout(slow);
  visit++;
  arriving = current = null;
  closeTalk();
  box.hidden = true;
  document.body.classList.remove('thinking');
}
