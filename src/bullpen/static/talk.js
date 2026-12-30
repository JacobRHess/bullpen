// The conversation in the brain view, and the box under it: it talks to the one agent that is open there, and to nobody else.
// Only what the user types here and sends with Enter or a button goes out. What agents answer is shown as text.
import { make, place, put } from './dom.js';
import { Tail } from './scroll.js';
import { conversation, findsFor, lengthOf, mailOf, standing, together } from './talk-words.js';

const POLL_MS = 1500, SENDING_MS = 400, LOOK_MS = 10e3, FAR_LOOK_MS = 30e3, GIVE_UP_MS = 45e3, COUNT_FROM = 0.8;
const EACH_MS = 300, CALM_MS = 4000, SETTLE_MS = 600, FRESH_MS = 15e3, CATCH_UP_MS = 5000;
const TALKING = new Set(['claude', 'codex', 'opencode', 'ollama', 'comfyui', 'claude-desktop', 'copilot']), TERMINALS = new Set(['claude', 'codex']);
const ONLY_TO_LOOK = 'This page can only look. Press "Ask the manager" for one where you can talk.';
const UNSURE = 'It is not certain that it was sent. Look at the agent before you send it again.';
const TAKE = 'Take it to its lead';
const UNSURE_RELEASE = 'It is not certain that another helper went. Look in the office before you press it again.';

const log = make('div', 'talk-log'), to = make('p', 'talk-to'), hint = make('p', 'talk-hint'), costs = make('p', 'talk-costs');
const box = make('textarea'), button = make('button', 'key', 'Send'), count = make('span', 'talk-count'), pick = make('select');
const form = make('form', 'talk-form', box, button), trouble = make('p', 'talk-trouble'), onward = act('', () => toLead(box.value));
const COPY = 'Copy the command', COPIED = 'Copied';
const command = act(COPY, copyCommand);
const page = Object.assign(make('a', 'key onward', 'Open it in Claude'), { target: '_blank', rel: 'noopener' });
/** Holds the conversation still while something around it changes. */
export const talkTail = new Tail(log);
/** For what cannot wait, right above the message box. */
export const urgent = make('div', 'talk-urgent');
const found = make('details', 'talk-found'), foundWords = make('summary'), foundList = make('div', 'talk-found-list'), foundAll = make('button', 'key'), foundAway = make('button', 'key');
const halt = make('button', 'key halt', 'Stop it'), another = act('Send another one with these words', () => sendAnother());
found.append(foundWords, foundList, foundAll, foundAway);
const windows = make('div', 'talk-windows');
windows.setAttribute('role', 'group');
windows.setAttribute('aria-label', 'Which window gets your message');
export const talkBox = make('section', 'talk', log, make('div', 'to-latest', talkTail.jump), urgent, found, windows, make('div', 'talk-line', make('div', '', to, hint), halt), page, command, onward, pick, form, another, trouble, make('div', 'talk-foot', costs, count));

Object.assign(box, { rows: 1, id: 'talk-text', spellcheck: true, autocomplete: 'off' });
button.type = 'submit';
onward.classList.add('onward');
command.classList.add('onward');
log.tabIndex = 0;
log.setAttribute('role', 'log');
log.setAttribute('aria-label', 'Conversation');
trouble.setAttribute('role', 'alert');
pick.setAttribute('aria-label', 'Model to talk to');

// Everything is kept by worker id, so that a message to one can never land in the chat of another.
const chats = new Map(), looks = new Map(), drafts = new Map(), picked = new Map(), notes = new Map(), told = new Map();
// What became of messages while nobody read that chat, a message that may or may not have arrived, and who gets one now.
const news = new Map(), unsure = new Map(), busy = new Set();
let claimed = Promise.resolve(null), prose = (text) => make('div', 'body', text);
let current = null, token = null, barred = '', here = new Set();
// What the open agent's own transcript says, from the brain view.
let story = [];
// said is about what the user just did, lost only that the server is silent, so it never hides said.
let said = '', lost = '', usable = false, homeless = false, wentAt = -Infinity;

export function startTalk(options) {
  ({ claimed, prose } = options);
  claimed.then((t) => { token = t; if (t) catchUp(); }, (e) => { barred = `This page cannot send messages. ${e.message}`; }).then(() => { if (current) { draw(); look(); follow(targetOf(current)); } });
}

async function post(route, body) {
  let r, answer;
  try {
    r = await fetch(`api/${route}`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Bullpen': '1', 'X-Bullpen-Token': token }, body: JSON.stringify(body), signal: AbortSignal.timeout(GIVE_UP_MS) });
    answer = await r.json();
  } catch (e) {
    throw Object.assign(new Error(e.name === 'TimeoutError' ? 'Bullpen did not answer in time.' : 'Bullpen could not be reached.'), { unsure: true });
  }
  if (answer?.result === 'ok') return answer;
  throw Object.assign(new Error(answer?.message || `Bullpen answered with error ${r.status}.`), { unsure: answer?.result !== 'rejected' });
}

// Who ------------------------------------------------------------------------

const released = (w) => w.parent === 'manager';
// One that is through hears nothing. What is typed to it then goes to another one.
const isHelper = (w) => released(w) && lookFor(w)?.way !== 'chat';
// Known at once, before the server has said more.
const reachable = (w) => TALKING.has(w.kind);
// An idle Ollama has no model in memory, so the chat is with the one picked here.
const targetOf = (w) => picked.get(w.id) ?? w.id;
const lookFor = (w) => looks.get(targetOf(w));

async function look() {
  if (!token || !current || !reachable(current)) return;
  const id = targetOf(current), known = looks.get(id);
  looks.set(id, { ...known, state: current.state, at: performance.now() });
  let seen;
  try {
    seen = await post('talk/look', { worker: id });
  } catch (e) {
    // Sending checks everything again, so one failed look must not take the box away.
    seen = { ...(known?.way ? known : { way: 'chat' }), hint: `Bullpen cannot tell whether it takes a message right now. ${e.message}` };
  }
  // Who has left is no longer known to have had a lead.
  looks.set(id, { models: [], ...seen, lead: seen.lead ?? known?.lead ?? null, to: seen.to ?? known?.to ?? null, state: looks.get(id).state, at: performance.now() });
  if (current && targetOf(current) === id) draw();
}

/** Opens the chat with this worker. The box takes the focus, unless somebody walks through the agents with the keys. */
export function openTalk(worker) {
  keep();
  current = worker;
  usable = homeless = false;
  lost = '';
  warn('');
  seenNews(targetOf(worker));
  box.value = drafts.get(worker.id) ?? '';
  log.replaceChildren();
  story = [];
  looks.delete(targetOf(worker));
  draw();
  grow();
  talkTail.toEnd();
  look();
  follow(targetOf(worker));
  const at = document.activeElement, byKeys = at?.closest('nav') && at.matches(':focus-visible');
  if (!byKeys && !box.disabled && !form.hidden && !matchMedia('(pointer: coarse)').matches) box.focus({ preventScroll: true });
}

/** Items for `together`, each with a key, the data it is made from and build(), which gives its element. */
export function tellStory(id, items) {
  if (id !== current?.id) return;
  story = items;
  drawLog();
}

export function updateTalk(worker) {
  if (worker.id !== current?.id) return;
  current = worker;
  const seen = lookFor(worker), wait = TERMINALS.has(worker.kind) || usable ? LOOK_MS : FAR_LOOK_MS;
  if (seen && (seen.state !== worker.state || ((TERMINALS.has(worker.kind) || seen.way === 'none') && performance.now() - seen.at > wait))) look();
}

export function closeTalk() {
  keep();
  current = null;
}

/** The office tells who is here. An idle Ollama is replaced by the model it loads. Gives that one's id once it is there, and takes the draft along. */
export function movedTo(workers) {
  here = new Set(workers.map((w) => w.id));
  restore();
  handOver();
  const next = current && !workers.some((w) => w.id === current.id) && picked.get(current.id);
  if (!next || !workers.some((w) => w.id === next)) return null;
  drafts.set(next, box.value);
  picked.delete(current.id);
  return next;
}

// What came back through a lead is found in the chat of that lead once the subagent has left.
function handOver() {
  for (const [id, what] of news) {
    const to = here.has(id) ? null : chats.get(id)?.at(-1)?.to;
    if (!here.has(to)) continue;
    news.delete(id);
    if (current?.id !== to) news.set(to, what);
    follow(to);
    changed();
  }
}

function keep() { if (current) remember(current.id, box.value); }

// Kept by the server, because this page has another address after every start of Bullpen.
const saving = new Map(), KEEP_MS = 700;
function remember(id, text) {
  if ((drafts.get(id) ?? '') === text) return;
  if (text) drafts.set(id, text); else drafts.delete(id);
  if (!token) return;
  clearTimeout(saving.get(id));
  saving.set(id, setTimeout(async () => {
    saving.delete(id);
    try { await post('talk/draft', { worker: id, text: drafts.get(id) ?? '' }); } catch (e) { console.warn('A draft could not be kept.', e.message); }
  }, KEEP_MS));
}

let restored = null;
// Once, for everybody who is here by then or comes later. What was typed since on this page counts more.
function restore() {
  if (!restored) return;
  for (const id of here) {
    const found = restored[conversation(id)];
    if (!found) continue;
    delete restored[conversation(id)];
    if (found.note) note(id, found.note);
    if (drafts.get(id) || (current?.id === id && box.value)) continue;
    drafts.set(id, found.text);
    if (current?.id === id) { box.value = found.text; draw(); grow(); }
  }
}

/** Whether something typed to this one was not sent yet. */
export const draftFor = (id) => Boolean((current?.id === id ? box.value : drafts.get(id) ?? '').trim());
// What it looks like ---------------------------------------------------------

function draw() {
  const w = current, seen = lookFor(w), looked = seen?.way, helper = Boolean(looked) && isHelper(w);
  const way = looked ?? (reachable(w) ? 'chat' : 'none');
  const load = seen?.load, models = seen?.models ?? [], locked = !token, needsModel = models.length > 0;
  const name = picked.has(w.id) ? targetOf(w).slice('ollama:'.length) : w.name;
  // What is being typed must not vanish because the other one did. Without words there is no dead box.
  const stuck = way === 'none' && Boolean(box.value.trim());
  if (way !== 'none' && looked) usable = true;
  if (way === 'none' && !stuck && !form.hidden && document.activeElement === box) homeless = true;
  talkBox.dataset.way = way;
  talkBox.dataset.state = w.state;
  form.hidden = way === 'none' && !stuck;
  box.disabled = locked || needsModel;
  button.disabled = box.disabled || stuck;
  if (homeless && way !== 'none' && !box.disabled) {
    homeless = false;
    if ([document.body, null].includes(document.activeElement)) box.focus({ preventScroll: true });
  }
  onward.hidden = locked || way !== 'none' || (!w.parent && !seen?.instead) || !here.has(seen?.to);
  command.hidden = way !== 'none' || !seen?.copy;
  if (!command.hidden) command.title = seen.copy;
  halt.hidden = locked || !seen?.stop;
  halt.title = seen?.stop ?? '';
  put(halt, released(w) ? 'Call it back' : 'Stop it');
  another.hidden = locked || helper || !released(w) || !seen?.helper || !box.value.trim();
  page.hidden = (way !== 'none' && w.state !== 'waiting') || !w.page?.startsWith('https://claude.ai/code/');
  if (!page.hidden) page.href = w.page;
  nameOnward();
  put(button, helper ? 'Release another with this task' : load ? `Load ${load.model} and send` : 'Send');
  button.classList.toggle('wide', helper || Boolean(load));
  form.classList.toggle('stacked', helper || Boolean(load));

  const lead = seen?.lead;
  to.replaceChildren(...(way === 'none' || !(w.parent || picked.has(w.id)) || (released(w) && !helper) ? [] : helper ? [make('b', '', w.name), ' is through.']
    : w.parent && !released(w) ? ['Goes to its lead', ...(lead ? [', ', make('b', '', lead), ','] : ''), ' who is asked to pass it on to ', make('b', '', w.name)]
      : ['To ', make('b', '', name)]));
  put(hint, locked && way !== 'none' ? barred || ONLY_TO_LOOK
    : way === 'none' ? `${looked ? seen.why : unreachable(w)}${stuck ? ' What you typed is kept here.' : ''}`
      : helper ? `${seen?.hint ? `${seen.hint} ` : ''}Another helper would go to ${seen?.helper?.project ?? 'the same project'}.`
        : needsModel ? 'No model is loaded. Pick one to talk to.'
          : load ? `${load.model} is not loaded. It takes about ${load.gb} GB of memory, first of all graphics memory, which ComfyUI then has less of.`
            : seen?.hint ?? '');
  hint.classList.toggle('stop', way === 'none' || locked);
  button.title = locked || way === 'none' ? '' : seen?.costs ?? '';
  const label = helper ? 'Task for another helper' : w.parent && !released(w) ? `Message for ${w.name}, through its lead` : `Message to ${name}`;
  box.setAttribute('aria-label', label);
  box.placeholder = locked ? '' : w.kind === 'comfyui' ? 'Describe the picture. Enter sends.' : helper ? 'What should another one look into?' : matchMedia('(pointer: coarse)').matches ? 'Type here. Enter sends.' : 'Type here. Enter sends, Shift+Enter starts a new line.';

  const choices = w.kind === 'ollama' && !w.place && (needsModel || picked.has(w.id)) && !locked;
  pick.hidden = !choices;
  if (needsModel && pick.dataset.for !== models.join('\n')) {
    pick.dataset.for = models.join('\n');
    pick.replaceChildren(Object.assign(make('option', '', 'Pick a model'), { value: '' }), ...models.map((m) => Object.assign(make('option', '', m), { value: m })));
    pick.value = '';
  }
  drawWindows(way === 'none' || locked ? [] : seen?.windows ?? []);
  measure();
  drawFinds();
  drawLog();
}

// One conversation in several windows. A message goes to one of them, and the user can choose which.
function drawWindows(all) {
  const now = JSON.stringify([current.id, all]);
  windows.hidden = all.length < 2;
  if (windows.drawn === now) return;
  windows.drawn = now;
  if (all.length < 2) { windows.replaceChildren(); return; }
  const keys = all.map(({ pid, words, goes }) => {
    const b = act(`${words[0].toUpperCase()}${words.slice(1)}`, () => useWindow(pid));
    b.className = 'key';
    b.setAttribute('aria-pressed', String(goes));
    return b;
  });
  windows.replaceChildren(make('p', '', `This conversation is open in ${all.length} windows. Your message goes to the one marked here:`), ...keys, make('p', '', 'Each window goes on by itself and does not see what the other one does. If you do not need both, close one of them yourself.'));
}

async function useWindow(pid) {
  const { id } = current;
  try { await post('talk/window', { worker: id, window: pid }); warn(''); } catch (e) { warn(e.message); }
  if (current?.id === id) look();
}

const unreachable = (w) => `You cannot talk to ${w.name} from here. It has no way for another program to send it a message. Type it there.`;

async function copyCommand() {
  const { copy } = lookFor(current) ?? {};
  try { await navigator.clipboard.writeText(copy); warn(''); put(command, COPIED); } catch { warn(`The browser did not allow copying. The command is: ${copy}`); return; }
  setTimeout(() => put(command, COPY), 2000);
}

function nameOnward() { const { instead } = lookFor(current) ?? {}; put(onward, instead ? `Talk to ${instead}` : box.value.trim() ? TAKE : 'Talk to its lead'); }

function drawLog() {
  const id = targetOf(current), messages = chats.get(id) ?? [], none = lookFor(current)?.way === 'none';
  const had = new Map([...log.children].map((n) => [n.dataset.key, n]));
  const rows = together(story, messages).map((row) => (row.item ? [`s${row.item.key}`, row.state ? [row.item.data, row.state] : row.item.data, () => withState(row.item.build(), row.state)] : [`m${row.m.id}`, [row, none, here.has(row.m.to)], () => message(row)]));
  rows.push(...(notes.get(id) ?? []).map((n, i) => [`n${i}`, n, () => make('p', 'talk-note', n)]));
  // Last, where the user looks, and apart from its message, so that a press on a button never meets a new one.
  const asks = [...messages.filter((m) => m.ask).map((m) => m.ask), ...(lookFor(current)?.asks ?? [])];
  rows.push(...asks.map((ask) => [`a${ask.id}`, ask, () => asking(ask)]));
  const nodes = rows.map(([key, data, build]) => {
    const body = JSON.stringify(data), old = had.get(key);
    if (old?.body === body) return old;
    const node = build();
    node.dataset.key = key;
    node.body = body;
    return node;
  });
  // What it costs is said until the first message has gone. Later it is on the button.
  put(costs, messages.length ? '' : button.title);
  talkTail.change(() => place(log, nodes));
  for (const n of nodes) n.look?.();
  put(talkTail.jump, asks.length ? 'It needs your permission' : 'Jump to latest');
}

function withState(node, state) {
  if (state) node.append(make('p', 'talk-stand', state));
  return node;
}

const time = (at) => new Date(at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

function message({ m, known, live }) {
  const parts = [], going = m.result === 'sent' && !m.replyDone;
  if (!known) {
    const [words, bad] = standing(m), mine = make('div', 'talk-you', make('div', 'talk-who', m.about ? `You, for ${m.about}` : 'You', make('time', '', time(m.at))), make('div', 'body read', m.text)), foot = make('p', `talk-stand${bad ? ' bad' : ''}`, words);
    if (m.result === 'waiting' && m.cancel) foot.append(act('Cancel', () => cancel(m)));
    if (m.result === 'skipped') {
      if (lookFor(current)?.way !== 'none') foot.append(act('Edit it', () => edit(m.text)));
      else if (here.has(m.to)) foot.append(act(TAKE, () => toLead(m.text)));
    }
    parts.push(mine, foot);
  }
  const from = m.lead && !m.about ? `${m.lead}, its lead` : 'Answer';
  if (m.reply) parts.push(make('div', `talk-it${m.replyDone ? '' : ' going'}`, make('div', 'talk-who', from, ...(m.replyDone ? [] : [make('i', '', 'still working')])), prose(m.reply)));
  else if (m.result === 'sent' && !(going && live && !m.ask)) parts.push(make('p', 'talk-stand', m.replyDone ? m.message || 'No answer came.' : m.ask ? 'It waits for you' : 'Waiting for its answer'));
  return make('article', 'talk-message', ...parts);
}

// The commands that were on the screen to their very end.
const readAsks = new Set();

// Its command is text that a model wrote: shown whole and as it is, and nothing runs unless the user presses Allow,
// which works only once its end was seen.
function asking(ask) {
  const text = make('pre', '', ask.detail), whole = `${ask.id}\n${ask.detail}`, unread = make('p', 'talk-unread', 'Scroll to the end to allow it');
  let sending = false;
  const yes = make('button', 'key', 'Allow once'), no = make('button', 'key', 'Refuse'), both = [yes, no];
  const draw = () => { no.disabled = sending; yes.disabled = sending || !readAsks.has(whole); unread.hidden = readAsks.has(whole); };
  // Not laid out, it has no height, and then nobody can have read it.
  const look = () => { if (text.clientHeight && text.scrollTop + text.clientHeight >= text.scrollHeight - 2) readAsks.add(whole); draw(); };
  const reply = (say) => async () => {
    if (sending || (say && !readAsks.has(whole))) return;
    sending = true;
    draw();
    const id = targetOf(current);
    try {
      take(id, (await post('talk/allow', { worker: id, ask: ask.id, yes: say })).messages);
      const seen = looks.get(id);
      if (seen?.asks) seen.asks = seen.asks.filter((a) => a.id !== ask.id);
      warn('');
    } catch (e) {
      warn(e.message);
      sending = false;
      draw();
    }
    if (current && targetOf(current) === id) drawLog();
    follow(id);
  };
  yes.addEventListener('click', reply(true));
  no.addEventListener('click', reply(false));
  for (const b of both) b.type = 'button';
  text.tabIndex = 0;
  text.setAttribute('role', 'region');
  text.setAttribute('aria-label', 'What it wants to do');
  text.addEventListener('scroll', look);
  new ResizeObserver(look).observe(text);
  const words = [make('p', '', `${ask.wants}:`), text];
  if (ask.whole) words.push(unread);
  else words.push(make('p', '', 'Not all of it can be shown, so it cannot be allowed from here.'));
  const box = make('div', 'talk-ask', ...words, make('div', 'talk-ask-keys', ...(ask.whole ? both : [no])));
  box.setAttribute('role', 'group');
  box.setAttribute('aria-label', 'It asks for your permission');
  box.look = look;
  draw();
  return box;
}

// Nothing that was typed is lost: what is in the box already stays below it.
const joined = (text, typed) => (!text ? typed : typed.trim() && typed.trim() !== text ? `${text}\n${typed}` : text);

function edit(text) {
  box.value = joined(text, box.value);
  warn('');
  draw();
  grow();
  box.focus();
}

function toLead(text) {
  const { to } = lookFor(current);
  drafts.set(to, joined(text.trim(), drafts.get(to) ?? ''));
  if (box.value.trim() === text.trim()) box.value = '';
  dispatchEvent(new CustomEvent('bullpen-show', { detail: { id: to } }));
}

function act(words, job) {
  const b = make('button', 'talk-act', words);
  b.type = 'button';
  b.addEventListener('click', job);
  return b;
}

// What helpers found for this agent. A model wrote it, so it goes nowhere until the user has it open and presses.
const AT_ONCE = 3;
let reports = [], listed = [], singles = [], spare = [], drawnFinds = '', giving = false;
const givenNow = new Set(), nameOf = (f) => `${f.report} ${f.number}`;

export function offerFinds(all) {
  reports = all;
  if (current) drawFinds();
}

/** Unfolds them in the open chat. False if there are none that can be given from here. */
export function openOffers() { found.open = !found.hidden; return found.open; }

function drawFinds() {
  const id = targetOf(current), all = token && lookFor(current)?.way !== 'none' ? findsFor(reports, id).filter((f) => !givenNow.has(nameOf(f))) : [];
  listed = all.slice(0, AT_ONCE);
  found.hidden = !all.length;
  foundAll.hidden = listed.length < 2;
  spare = all.slice(AT_ONCE);
  foundAway.hidden = !spare.length;
  put(foundAway, `Put the ${spare.length === 1 ? 'other one' : `other ${spare.length}`} away`);
  for (const b of [foundAll, foundAway, ...singles]) b.disabled = giving;
  const now = JSON.stringify([id, all.length, listed]);
  if (now === drawnFinds) return;
  if (JSON.parse(drawnFinds || '[]')[0] !== id) found.open = false;
  drawnFinds = now;
  const did = all.filter((f) => f.work && !f.cut).length, rest = all.length - did;
  put(foundWords, `Chudlings ${[did && `did ${did} job${did === 1 ? '' : 's'}`, rest && `found ${rest} thing${rest === 1 ? '' : 's'}`].filter(Boolean).join(' and ')} for it`);
  put(foundAll, all.length > listed.length ? `Give it these ${listed.length}` : listed.length === 2 ? 'Give it both' : `Give it all ${listed.length}`);
  singles = listed.map((f) => act('Give it this', () => give([f])));
  foundList.replaceChildren(...listed.map((f, i) => make('div', 'talk-find', make('p', '', f.title, singles[i]), make('small', '', f.where), make('p', 'body', f.detail), ...(f.work ? [change(f)] : []))));
}

const changes = new Map();

// Read only when somebody wants to see it. A model wrote it, so it is shown as text.
function change(f) {
  const text = make('pre', '', changes.get(nameOf(f)) ?? 'Reading it'), box = make('details', 'talk-change', make('summary', '', 'See the change'), text);
  text.tabIndex = 0;
  box.addEventListener('toggle', async () => {
    if (!box.open || changes.has(nameOf(f))) return;
    try {
      const { text: words, whole } = await post('talk/work', { report: f.report, finding: f.number });
      changes.set(nameOf(f), whole ? words : `${words}\n\nThis is only the beginning of it.`);
      put(text, changes.get(nameOf(f)));
    } catch (e) { put(text, e.message); }
  });
  return box;
}

async function give(some) {
  if (giving || !some.length) return;
  const id = targetOf(current), open = () => current && targetOf(current) === id;
  giving = true;
  warn('');
  drawFinds();
  try {
    const { messages } = await post('talk/give', { worker: id, findings: some.map((f) => [f.report, f.number]) });
    for (const f of some) givenNow.add(nameOf(f));
    asked.set(id, (asked.get(id) ?? 0) + 1);
    take(id, messages);
    if (open()) { found.open = false; drawLog(); talkTail.toEnd(); }
  } catch (e) {
    if (open()) warn(e.unsure ? `${e.message} ${UNSURE}` : `Nothing was given. ${e.message}`); else note(id, e.message);
  }
  giving = false;
  if (current) drawFinds();
  follow(id);
}

async function putAway() {
  if (giving || !spare.length) return;
  const id = targetOf(current), some = spare;
  giving = true;
  drawFinds();
  try {
    await post('talk/away', { worker: id, findings: some.map((f) => [f.report, f.number]) });
    for (const f of some) givenNow.add(nameOf(f));
    note(id, `${some.length === 1 ? 'One finding was' : `${some.length} findings were`} put away. You can still read them under Reports.`);
  } catch (e) { if (current && targetOf(current) === id) warn(e.message); else note(id, e.message); }
  giving = false;
  if (current) { drawFinds(); drawLog(); }
}

foundAway.type = 'button';
foundAway.title = 'They are not offered here any more. The reports keep them.';
foundAway.addEventListener('click', putAway);
foundAll.type = 'button';
foundAll.addEventListener('click', () => give(listed));

// Sending --------------------------------------------------------------------

function warn(words) { said = words; put(trouble, said || lost); }

const guarded = () => (Boolean(lookFor(current)) && isHelper(current)) || Boolean(lookFor(current)?.load);

function measure() {
  const most = lookFor(current)?.most, long = lengthOf(box.value);
  put(count, most && long > most * COUNT_FROM ? `${long} of ${most}` : '');
  count.classList.toggle('over', Boolean(most) && long > most);
}

function grow() {
  box.style.height = 'auto';
  box.style.height = `${box.scrollHeight + box.offsetHeight - box.clientHeight}px`;
}

function note(id, words) { notes.set(id, [...(notes.get(id) ?? []), words].slice(-3)); }

// A paired phone has no crypto.randomUUID, because browsers keep that for https and localhost.
const newName = () => [...crypto.getRandomValues(new Uint8Array(16))].map((n) => n.toString(16).padStart(2, '0')).join('');

async function send() {
  const worker = current, id = targetOf(worker), text = box.value.trim(), seen = lookFor(worker), helper = Boolean(seen) && isHelper(worker);
  if (!token || box.disabled || form.hidden) return;
  if (button.disabled) { warn('Nothing was sent, because it cannot get a message now.'); return; }
  if (busy.has(id)) { warn('Your last message to it is still going out. Try again in a moment.'); return; }
  if (!text) { warn(helper ? 'Type a task first.' : 'Type a message first.'); return; }
  if (seen?.most && lengthOf(text) > seen.most) { warn(`This is ${lengthOf(text)} characters long, and ${seen.most} is the most that can be sent there.`); return; }
  // The same words again after a lost reply carry the same name, so the server sends them only once.
  const before = unsure.get(id), once = before?.text === text ? before.once : newName();
  busy.add(id);
  unsure.delete(id);
  warn('');
  box.value = '';
  remember(worker.id, '');
  measure();
  grow();
  const shown = { id: 'new', at: Date.now(), text, result: 'sending', message: '', reply: null, replyDone: false, lead: null };
  if (!helper) { chats.set(id, [...(chats.get(id) ?? []), shown]); draw(); talkTail.toEnd(); }
  try {
    if (helper) await releaseAnother(id, seen, text);
    else {
      const answer = await post('talk/say', { worker: id, text, load: Boolean(seen?.load), once });
      take(id, answer.messages);
      if (answer.again) note(id, 'You sent the same words a moment ago, so they were not sent again.');
    }
  } catch (e) {
    chats.set(id, (chats.get(id) ?? []).filter((m) => m !== shown));
    if (current?.id === worker.id) box.value = joined(text, box.value); else drafts.set(worker.id, joined(text, drafts.get(worker.id) ?? ''));
    if (e.unsure && !helper) unsure.set(id, { text, once, worker: worker.id });
    const words = e.unsure ? `${e.message} ${helper ? UNSURE_RELEASE : UNSURE}` : `Nothing was sent. ${e.message}`;
    if (current?.id === worker.id) warn(words); else { note(id, words); tellNews(id, { words: e.unsure ? 'Not certain' : 'Not sent', bad: true }); }
  } finally {
    busy.delete(id);
    asked.set(id, (asked.get(id) ?? 0) + 1);
  }
  if (current) { draw(); grow(); }
  follow(id);
}

async function sendAnother() {
  const worker = current, id = targetOf(worker), text = box.value.trim(), seen = lookFor(worker);
  if (!text || busy.has(id)) return;
  busy.add(id);
  another.disabled = true;
  try {
    await releaseAnother(id, seen, text);
    if (current?.id === worker.id && box.value.trim() === text) box.value = '';
    warn('');
    remember(worker.id, '');
  } catch (e) { warn(e.unsure ? `${e.message} ${UNSURE_RELEASE}` : `Nobody went. ${e.message}`); }
  busy.delete(id);
  another.disabled = false;
  if (current) { draw(); grow(); }
}

halt.type = 'button';
halt.addEventListener('click', async () => {
  const id = targetOf(current), open = () => current && targetOf(current) === id;
  halt.disabled = true;
  try { note(id, (await post('talk/stop', { worker: id })).say); if (open()) warn(''); } catch (e) { if (open()) warn(e.message); }
  halt.disabled = false;
  if (open()) { drawLog(); look(); }
  follow(id);
});

async function releaseAnother(id, seen, task) {
  if (!seen?.helper) throw new Error('Bullpen does not know where this helper is.');
  const { say, released } = await post('crew/release', { count: 1, project: seen.helper.project, task });
  if (!released.length) throw new Error(say);
  dispatchEvent(new CustomEvent('bullpen-crew', { detail: { ids: released } }));
  note(id, say);
}

async function cancel(m) {
  const id = targetOf(current);
  try {
    const { cancelled } = await post('waiting/cancel', { id: m.cancel });
    if (!cancelled) note(id, 'It was already on its way, so it could not be cancelled.');
  } catch (e) {
    warn(e.message);
  }
  follow(id);
}

form.addEventListener('submit', (e) => { e.preventDefault(); send(); });
box.addEventListener('keydown', (e) => {
  if (e.key !== 'Enter' || e.shiftKey || e.isComposing) return;
  e.preventDefault();
  if (e.repeat) return;
  // What costs more than a message is started by its own button, so Enter only goes there.
  if (guarded() && !button.disabled) { button.focus(); wentAt = performance.now(); } else send();
});
// The same press of Enter, held down, or an impatient second one must not start it.
button.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && (e.repeat || performance.now() - wentAt < SETTLE_MS)) e.preventDefault();
});
box.addEventListener('input', () => { warn(''); measure(); grow(); nameOnward(); another.hidden = !(released(current) && !isHelper(current) && lookFor(current)?.helper && box.value.trim()); remember(current.id, box.value); });
pick.addEventListener('change', () => {
  if (pick.value) picked.set(current.id, `ollama:${pick.value}`); else picked.delete(current.id);
  draw();
  look();
  follow(targetOf(current));
  if (!box.disabled) box.focus();
});

// What comes back ------------------------------------------------------------

const OPEN = (m) => !m.replyDone;
// Per chat: the timer of its next question, and how many messages went out, to tell an old reply from a new one.
const loops = new Map(), asked = new Map();
const ASKING = 'asking';

const changed = () => setTimeout(() => dispatchEvent(new CustomEvent('bullpen-mail')), 0);
function tellNews(id, what) { if (!current || targetOf(current) !== id) { news.set(id, what); changed(); } }
function seenNews(id) { if (news.delete(id)) changed(); }

/** Whether something typed to an agent waits in its box. */
export const hasDraft = () => Boolean(box.value.trim()) || [...drafts.values()].some((d) => d.trim());

/** What the list and the office show about the chat with this one: {words, bad, answer}, or null. */
export const mailFor = (id) => news.get(id) ?? (chats.get(id)?.some((m) => m.result === 'waiting' && !m.about) ? { words: 'Message waits' } : null);
export const withMail = () => [...new Set([...news.keys(), ...chats.keys()])].filter(mailFor);

// The office shows both sides: a bubble with your words when they go, and one with the answer when it comes.
function take(id, messages) {
  const before = told.get(id), now = new Map(), mail = JSON.stringify(mailFor(id));
  for (const m of messages) {
    if (m.about) continue; // told already, over the one it was for
    const arrived = ['sent', 'queued'].includes(m.result), answered = Boolean(m.reply && m.replyDone), was = before?.get(m.id);
    now.set(m.id, { arrived, answered, over: m.replyDone, ask: m.ask?.id });
    if (!was && ((!before && !OPEN(m)) || Date.now() - m.at > FRESH_MS)) continue; // an old message that is only read again
    if (arrived && !was?.arrived) dispatchEvent(new CustomEvent('bullpen-talk', { detail: { id, who: 'you', text: m.text } }));
    if (answered && !was?.answered) dispatchEvent(new CustomEvent('bullpen-talk', { detail: { id, who: 'it', text: m.reply } }));
    const what = m.replyDone && !was?.over ? mailOf(m) : null;
    if (what) tellNews(id, what);
  }
  const asks = messages.find((m) => m.ask && !m.replyDone);
  if (asks && before?.get(asks.id)?.ask !== asks.ask.id) tellNews(id, { words: 'Needs your permission', bad: true });
  told.set(id, now);
  chats.set(id, messages);
  settle(id, messages);
  if (JSON.stringify(mailFor(id)) !== mail) changed();
}

// A message whose confirmation was lost turns up in the chat after all, so it must not stay in the box to be sent again.
function settle(id, messages) {
  const lostOne = unsure.get(id);
  if (!lostOne || !messages.some((m) => m.once === lostOne.once)) return;
  unsure.delete(id);
  if (current?.id === lostOne.worker) {
    if (box.value.trim() === lostOne.text) { box.value = ''; grow(); }
    warn('');
  } else if (drafts.get(lostOne.worker)?.trim() === lostOne.text) drafts.delete(lostOne.worker);
}

// Goes on for an agent that is no longer open, because its answer may still come. Every chat has its own pace, so
// that one slow tool does not hold up the others.
function follow(id) {
  if (!token) return;
  if (loops.get(id) === ASKING) { asked.set(id, (asked.get(id) ?? 0) + 1); return; }
  clearTimeout(loops.get(id));
  loops.set(id, setTimeout(() => ask(id), 0));
}

async function ask(id) {
  const before = asked.get(id), sending = busy.has(id), open = () => current && targetOf(current) === id;
  loops.set(id, ASKING);
  let wait = POLL_MS;
  try {
    const { messages } = await post('talk/chat', { worker: id });
    lost = '';
    if (sending || busy.has(id) || asked.get(id) !== before) wait = 100; // what was sent meanwhile is not in there
    else {
      take(id, messages);
      if (open()) drawLog();
      const going = messages.filter(OPEN);
      wait = going.some((m) => m.result === 'sending') ? SENDING_MS : going.length || unsure.has(id) ? (open() ? POLL_MS : Math.max(POLL_MS, loops.size * EACH_MS)) : open() ? CALM_MS : null;
    }
  } catch (e) {
    const matters = chats.get(id)?.length || unsure.has(id);
    if (open()) lost = matters ? `Bullpen cannot show what came of your messages. ${e.message}` : '';
    if (!open() && !matters) wait = null;
  }
  if (open()) put(trouble, said || lost);
  if (wait === null) loops.delete(id); else loops.set(id, setTimeout(() => ask(id), wait));
}

// Messages from before a reload, or from another page of this office.
async function catchUp() {
  try {
    const { workers, drafts: kept } = await post('talk/open', {});
    if (!restored) { restored = { ...kept }; restore(); }
    for (const id of workers) if (!loops.has(id)) follow(id);
  } catch (e) {
    console.warn('Bullpen could not ask for open messages.', e.message);
  }
  setTimeout(catchUp, CATCH_UP_MS);
}
