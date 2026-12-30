// The mail between the agents: who wrote what to whom, what you decide about it, and the switch. Agents wrote the texts
// and the names, so both are only ever shown as text.
import { CHAR_FOOT, CHAR_H, CHAR_W, drawCharacter } from './characters.js';
import { make, place, put } from './dom.js';
import { askWords, deskMail, fate, more, talkWords, threadsOf, when, where } from './mail-words.js';
import { mayAct, openActing, post } from './post.js';
import { RAMP } from './palette.js';
import { dressed } from './teams.js';

const POLL_MS = 4000, FLIGHT_MS = 1700, ARC = 34, KEPT = 400;
export const SWITCH = [
  ['off', 'Off', 'Off. No agent can send or read mail.'],
  ['mail', 'Mail', 'Agents can write to each other and read it when they look for mail. Bullpen types nothing.'],
  ['wake', 'Mail and wake up', 'When a question or its answer waits, Bullpen types one fixed line into the window of that agent once it is free. That starts a turn there and uses your plan. It does so at most 6 times an hour for one agent, and 4 times for the same two.'],
];
const LENGTHS = [15, 30, 45, 60];
const SETUP = 'uv run python -m bullpen.mail.setup install';

function button(words, act) {
  const b = make('button', 'key', words);
  b.type = 'button';
  b.addEventListener('click', act);
  return b;
}

function face(p) {
  const c = make('canvas', 'mail-face');
  c.width = CHAR_W;
  c.height = CHAR_H;
  c.setAttribute('aria-hidden', 'true');
  const kind = ['claude', 'codex', 'opencode'].includes(p.kind) ? p.kind : 'claude';
  drawCharacter(c.getContext('2d'), { kind, look: dressed(p.worker ?? p.address ?? 'unknown'), dir: 's', pose: 'stand', frame: 0 }, CHAR_W / 2, CHAR_FOOT);
  return c;
}

function letterNode(entry, now) {
  const [m] = entry, own = m.from.kind === 'bullpen', yours = m.from.kind === 'user';
  const node = make('article', `mail-one${own ? ' notice' : yours ? ' yours' : ''}`);
  const to = yours ? entry.map((x) => x.to.name).join(', ') : m.to.name;
  node.append(make('p', 'mail-who', make('b', '', own ? 'Bullpen' : yours ? 'You' : m.from.name), make('span', '', ' to '), make('b', '', to), make('time', '', when(m.at, now))));
  if (!own && !yours && !m.from.sure) node.append(make('p', 'mail-unsure', 'Which session sent this is not certain.'));
  node.append(make('p', 'mail-text', m.text));
  const fates = yours ? entry.map((x) => `${x.to.name}: ${fate(x, now)}`) : [fate(m, now)];
  node.append(make('p', 'soft', [m.asks && 'Asks for an answer', m.answers && !own && 'Answers an earlier message', ...fates].filter(Boolean).join('. ')));
  return node;
}

let box, keys, lengths, meaning, trouble, asks, people, list, none, notices, said, timer = 0, asked = 0, drawn = '';
const threads = new Map();

function build() {
  if (box) return;
  box = make('dialog');
  box.id = 'mail';
  box.setAttribute('aria-labelledby', 'mail-title');
  const title = make('h2', '', 'Mail between agents'), shut = button('Close', () => box.close());
  title.id = 'mail-title';
  keys = SWITCH.map(([state, words]) => button(words, () => act('api/mail/switch', { state })));
  lengths = LENGTHS.map((minutes) => button(`${minutes} min`, () => act('api/mail/switch', { minutes })));
  const group = (label, all) => { const g = make('div', 'mail-switch', ...all); g.setAttribute('role', 'group'); g.setAttribute('aria-label', label); return g; };
  [meaning, trouble, said, asks, people, list, none] = [make('p'), make('p', 'trouble'), make('p', 'mail-said'), make('div', 'mail-asks'), make('details', 'mail-people'), make('div', 'mail-list'), make('div')];
  said.setAttribute('role', 'status');
  list.tabIndex = 0;
  notices = button('Show a notice of the system when I have to decide', async () => { await Notification.requestPermission(); offerNotices(); });
  const howLong = make('div', 'mail-long', make('span', '', 'Agents may write to each other until I am asked:'), group('How long agents may write', lengths));
  box.append(make('header', '', title, shut), make('div', 'mail-top', group('Mail between agents', keys), meaning, howLong, said, trouble, people, notices), list);
  box.addEventListener('click', (e) => { if (e.target === box) box.close(); });
  box.addEventListener('close', () => { clearTimeout(timer); asked += 1; });
  document.body.append(box);
}

export async function openMail() {
  build();
  offerNotices();
  said.textContent = '';
  if (!box.open) box.showModal();
  await look();
}

async function look() {
  clearTimeout(timer);
  const mine = ++asked;
  try {
    const r = await fetch('api/mail', { signal: AbortSignal.timeout(15e3) });
    if (!r.ok) throw new Error((await r.text()) || `The server answered ${r.status}.`);
    const found = await r.json();
    if (mine === asked) draw(found);
  } catch (error) {
    if (mine === asked) trouble.textContent = `The mail cannot be shown. ${error.name === 'TypeError' ? 'Lost contact with the bullpen server.' : error.message}`;
  }
  if (mine === asked) timer = setTimeout(look, POLL_MS);
}

/** Resolves to true if it was done. The server says no to a page that can only look, so that one opens the other. */
async function act(path, body, show = '') {
  if (!mayAct()) { said.textContent = `${await openActing(show)} Do it there.`; return false; }
  try {
    const found = await post(path, body);
    draw(found.view ?? found);
    said.textContent = found.said ?? '';
    clearTimeout(timer);
    asked += 1;
    timer = setTimeout(look, POLL_MS);
    return true;
  } catch (error) { said.textContent = error.message; return false; }
}

const decide = (id, what) => act('api/mail/decide', { id, act: what }, 'mail');

function askNode(ask, minutes, now) {
  const { line, whole } = askWords(ask, now), node = make('section', 'mail-ask', make('h3', '', line), make('p', '', whole));
  if (ask.lines?.length) node.append(make('p', 'soft', 'The last words, written by the agents:'), ...ask.lines.map((l) => make('p', 'mail-line', make('b', '', `${l.from}:`), ` ${l.text}`)));
  const presses = ask.why === 'changed' ? [button('Let them write again', () => decide(ask.id, 'more'))] : [button(more(minutes), () => decide(ask.id, 'more')), button('Stop them', () => decide(ask.id, 'stop'))];
  node.append(make('div', 'mail-switch', ...presses));
  return node;
}

// What the user types must outlive every new look, so a thread keeps its nodes.
function threadNode(t, talk, minutes, now) {
  let n = threads.get(t.key);
  if (!n) {
    const faces = make('div', 'mail-faces'), names = make('h3'), about = make('p', 'soft'), state = make('p', 'mail-state'), press = button('', () => n.press()), all = make('div', 'mail-letters');
    const words = make('textarea'), send = button('Send', () => n.say()), form = make('div', 'mail-say', words, send);
    words.rows = 1;
    words.maxLength = 8000;
    words.placeholder = 'Write to them as yourself';
    words.setAttribute('aria-label', 'Write to them as yourself');
    n = { faces, names, about, state, press: null, key: press, all, words, node: make('section', 'mail-thread', make('header', '', faces, make('div', '', names, about, state), press), all, form) };
    threads.set(t.key, n);
  }
  const who = [...t.people.values()], shown = JSON.stringify([who, t.entries, day(now)]);
  if (n.shown !== shown) {
    n.shown = shown;
    n.faces.replaceChildren(...who.slice(0, 4).map(face));
    n.names.textContent = who.map((p) => p.name).join(' and ');
    n.about.textContent = who.map(where).filter((x, i, a) => a.indexOf(x) === i).join(' and ');
    n.all.replaceChildren(...t.entries.map((e) => letterNode(e, now)));
  }
  put(n.state, talkWords(talk));
  const rests = talk && (talk.stopped || talk.over);
  n.key.hidden = !talk;
  put(n.key, rests ? more(minutes) : 'Stop them');
  n.press = () => decide(talk.id, rests ? 'more' : 'stop');
  n.say = async () => {
    const text = n.words.value;
    if (text.trim() && await act('api/mail/say', { to: who.map((p) => p.address).filter(Boolean), text }, 'mail')) n.words.value = '';
  };
  return n.node;
}

const day = (at) => new Date(at).toDateString();

function draw(found) {
  // The same again would take away what the user is selecting.
  const now = Date.now(), same = JSON.stringify(found) + day(now);
  if (same === drawn && !trouble.textContent.startsWith('The mail cannot')) return;
  drawn = same;
  keys.forEach((b, i) => b.setAttribute('aria-pressed', String(SWITCH[i][0] === found.state)));
  lengths.forEach((b, i) => b.setAttribute('aria-pressed', String(LENGTHS[i] === found.minutes)));
  meaning.textContent = SWITCH.find(([state]) => state === found.state)?.[2] ?? '';
  const lost = found.computers.filter((c) => !c.reachable).map((c) => `${c.name}: ${c.why}`);
  if (found.damaged) lost.push(`${found.damaged} ${found.damaged === 1 ? 'file was' : 'files were'} not from the mail tools or damaged. ${found.damaged === 1 ? 'It was' : 'They were'} put aside in ${found.folder}.`);
  if (found.older) lost.push(`${found.older} open ${found.older === 1 ? 'session still has' : 'sessions still have'} older mail tools, which can send and read nothing. Start ${found.older === 1 ? 'it' : 'them'} again.`);
  trouble.textContent = [found.trouble, ...lost].filter(Boolean).join(' ');
  const open = people.open;
  people.replaceChildren(make('summary', '', `Who can read mail (${found.people.length})`), ...found.people.map((p) => make('p', '', make('b', '', p.name), ` ${where(p)}${p.state ? `, ${p.state}` : ''}`)));
  people.open = open;
  asks.replaceChildren(...(found.asks ?? []).map((a) => askNode(a, found.minutes, now)));
  const all = threadsOf(found.messages), here = new Set(all.map((t) => t.key));
  for (const key of threads.keys()) if (!here.has(key)) threads.delete(key);
  none.replaceChildren(...(all.length ? [] : [make('p', 'soft', found.people.length ? 'No mail yet.' : 'No agent has the mail tools yet. To see what giving them would change, run this in the Bullpen folder:'), ...(found.people.length ? [] : [make('code', '', SETUP)])]));
  const top = list.scrollTop;
  place(list, [asks, ...(all.length ? all.map((t) => threadNode(t, found.talks?.[t.key], found.minutes, now)) : [none])]);
  list.scrollTop = top;
}

/** The key that opens the mail. It stands with the others at the foot of the office. */
export function mailKey() {
  const b = make('button', 'key', 'Mail');
  b.title = 'What the agents write to each other';
  b.addEventListener('click', openMail);
  return b;
}

// What the user has to decide -------------------------------------------------

const canNotify = () => 'Notification' in globalThis && !document.documentElement.dataset.phone;
function offerNotices() { notices.hidden = !canNotify() || Notification.permission !== 'default'; }

/** The yellow bar beside the staff for conversations that want to go on, and a notice of the system for a new one. */
export class MailAsks {
  constructor(before) {
    this.node = make('button', 'need-mail', make('b'), make('span'));
    this.node.hidden = true;
    this.node.title = 'Decide about the mail between agents';
    this.node.addEventListener('click', openMail);
    this.told = null;
    before.before(this.node);
  }
  sync(mail, offline) {
    const all = mail?.asks ?? [], now = Date.now();
    this.node.hidden = !all.length || Boolean(offline);
    put(this.node.firstChild, all.length > 1 ? `${all.length} to decide` : 'Mail');
    put(this.node.lastChild, all.map((a) => askWords(a, now).line).join('. '));
    const fresh = all.filter((a) => !this.told?.has(`${a.id} ${a.why}`));
    this.told = new Set(all.map((a) => `${a.id} ${a.why}`));
    if (fresh.length && canNotify() && Notification.permission === 'granted') for (const a of fresh) this.notify(a, now);
    return fresh.length;
  }
  notify(ask, now) {
    const { line, whole } = askWords(ask, now), notice = new Notification(line, { body: whole, tag: `bullpen mail ${ask.id}` });
    notice.addEventListener('click', () => { focus(); openMail(); });
  }
}

/** The letters at the desks: what talk.js knows, and after that the mail between agents. */
export function lettersAt(state, withMail, mailFor) {
  const ids = () => [...new Set([...withMail(), ...Object.keys(state()?.mail?.unread ?? {}), ...(state()?.mail?.asks ?? []).flatMap((a) => a.workers)])];
  const of = (id) => mailFor(id) ?? deskMail(state()?.mail, id);
  return { mail: () => ids().filter(of), mailFor: of };
}

// Letters in the office --------------------------------------------------------

/** A letter flies from one desk to another for each message that is new since the page was opened. */
export class Letters {
  constructor() { this.known = null; this.flying = []; }
  get busy() { return this.flying.length > 0; }
  sync(mail, now) {
    const letters = mail?.letters ?? [], first = this.known === null;
    this.known ??= new Set();
    for (const { id, from, to } of letters) {
      if (this.known.has(id)) continue;
      this.known.add(id);
      if (!first) this.flying.push({ from, to, begin: now });
    }
    while (this.known.size > KEPT) this.known.delete(this.known.values().next().value);
  }
  /** `spot(id)` is the place over somebody's head, or null for one who is not there. */
  draw(g, spot, now, calm) {
    this.flying = this.flying.filter((l) => !calm && now - l.begin < FLIGHT_MS);
    for (const l of this.flying) {
      const a = spot(l.from), b = spot(l.to);
      if (!a || !b) continue;
      const part = (now - l.begin) / FLIGHT_MS, ease = part * part * (3 - 2 * part);
      drawLetter(g, Math.round(a.x + (b.x - a.x) * ease), Math.round(a.y + (b.y - a.y) * ease - Math.sin(part * Math.PI) * ARC));
    }
  }
}

function drawLetter(g, x, y) {
  g.fillStyle = RAMP.paper[0];
  g.fillRect(x - 8, y - 6, 16, 12);
  g.fillStyle = RAMP.paper[4];
  g.fillRect(x - 7, y - 5, 14, 10);
  g.fillStyle = RAMP.paper[2];
  for (let i = 0; i < 6; i++) { g.fillRect(x - 7 + i, y - 5 + i, 2, 1); g.fillRect(x + 5 - i, y - 5 + i, 2, 1); }
  g.fillStyle = RAMP.red[3] ?? RAMP.red[2];
  g.fillRect(x - 1, y, 2, 2);
}
