import { make } from './dom.js';
import { ago } from './status.js';

// The manager's reports, from the answer of POST /api/manager/report (Reports.facts in manager/reports.py).
// reportNodes(facts, {onPick(id), onWrite(), onStop(), onSeen(upto)}) returns new nodes. Draw again only when
// drawKey(facts) has changed, or a text that the user is selecting is lost. What was unfolded stays unfolded.
// REPORT_CSS goes into the panel's own style sheet and uses its colours.
// Agents and a model wrote most of these words, so they are only ever shown as text.
const STATES = { working: 'Working', waiting: 'Needs you', idle: 'Idle', open: 'Open' };
const HAPPENED = { finished: 'finished', asked: 'asked you something', failed: 'stopped with an error', left: 'was gone when Bullpen looked, and had been busy before' };
const MOST_EVENTS = 3;
const unfolded = new Map([['Everyone', true], ['Everyone else', true]]);

export const REPORT_CSS = `
.report h3 { font-size: 22px; }
.report > * + * { margin-top: 14px; }
.report .list > * + * { margin-top: 8px; }
.report .one { padding: 6px 10px 8px; border-left: 4px solid var(--edge); background: var(--ink); overflow-wrap: anywhere; }
.report .one.need { border-color: var(--waiting); }
.report .one.busy { border-color: var(--working); }
.report .one.failed { border-color: #d9737d; }
.report .one > * + * { margin-top: 3px; }
.report .name { display: flex; justify-content: space-between; gap: 12px; width: 100%; padding: 0; border: 0; background: none; color: inherit; font: inherit; text-align: left; }
.report button.name { cursor: pointer; }
.report button.name:hover > :first-child { text-decoration: underline; text-underline-offset: 3px; }
.report .name > :last-child { flex: none; color: var(--soft); font-size: 18px; }
.report .need .name > :last-child, .report .wants { color: var(--waiting); }
.report .busy .name > :last-child { color: var(--working); }
.report .soft { color: var(--soft); font-size: 18px; }
.report .bad { padding: 8px 12px 10px; background: var(--bad); overflow-wrap: anywhere; }
.report summary { font-size: 22px; }
.report details > * + * { margin-top: 8px; }
.report .bar { height: 10px; background: var(--deep); }
.report .bar i { display: block; height: 100%; background: var(--working); }
.report .bar i.low { background: var(--waiting); }
.report .bar i.out { background: #d9737d; }
.report .acts { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
`;

const count = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;
const soft = (...words) => make('p', 'soft', ...words);
const clock = (at) => new Date(at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
const day = (at) => new Date(at).toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' });
const when = (at, now) => (day(at) === day(now) ? clock(at) : `${day(at)}, ${clock(at)}`);

/** Everything that would look different, without the ages that change by themselves within a minute. */
export function drawKey(facts) {
  return JSON.stringify({ ...facts, at: Math.floor(facts.at / 60e3) });
}

function key(words, onClick, cls = 'key') {
  const b = make('button', cls, words);
  b.type = 'button';
  b.addEventListener('click', onClick);
  return b;
}

function fold(title, extra, ...content) {
  const box = make('details', '', make('summary', '', extra ? `${title} (${extra})` : title), ...content);
  box.open = unfolded.get(title) ?? false;
  box.addEventListener('toggle', () => unfolded.set(title, box.open));
  return box;
}

/** "2 need you, 1 working, 3 idle." Only counted, never guessed. */
export function headline(agents) {
  const need = agents.filter((a) => a.why).length, rest = agents.filter((a) => !a.why);
  const of = (state) => rest.filter((a) => a.state === state && a.stale === null).length;
  const parts = [[need, `${need} need${need === 1 ? 's' : ''} you`], [of('working'), `${of('working')} working`], [of('idle'), `${of('idle')} idle`], [of('open'), `${of('open')} open`]];
  const lost = rest.filter((a) => a.stale !== null).length;
  if (lost) parts.push([lost, `${lost} not seen just now`]);
  const said = parts.filter(([n]) => n).map(([, words]) => words).join(', ');
  return agents.length ? `${said}.` : 'Nobody is in the office.';
}

function stateWords(a, now) {
  if (a.stale !== null) return `Not seen for ${ago(a.stale, now)}`;
  const word = a.why === 'waiting' ? 'Waiting for you' : a.why === 'stopped' ? 'Stopped' : a.why === 'question' ? 'Asked you' : STATES[a.state];
  return a.since ? `${word} ${ago(a.since, now)}` : word;
}

/** What code knows it needs, or nothing. */
function needWords(a) {
  if (a.why === 'waiting') return `Needs your answer: ${a.activity ?? 'it did not say to what'}`;
  if (a.why === 'stopped') return `An error ended its turn: ${a.stopped}`;
  return a.why === 'question' ? 'Its last message ends in a question to you.' : null;
}

const full = (words) => (/[.!?…\]]$/.test(words) ? words : `${words}.`);

/** The model's words for one agent, on one line. */
export function lineWords({ did, doing, needs }) {
  return [did && full(did), doing && `Now: ${full(doing)}`, needs && `Needs: ${full(needs)}`].filter(Boolean).join(' ');
}

function nameRow(name, right, onPick) {
  const row = onPick ? key('', onPick, 'name') : make('p', 'name');
  row.append(make('span', '', name), make('span', '', right));
  return row;
}

function agentNode(a, now, onPick) {
  const node = make('div', `one${a.why === 'stopped' ? ' need failed' : a.why ? ' need' : a.state === 'working' && a.stale === null ? ' busy' : ''}`);
  node.append(nameRow(a.name, stateWords(a, now), onPick && (() => onPick(a.id))));
  const need = needWords(a), words = a.line && lineWords(a.line);
  if (need) node.append(make('p', 'wants', need));
  if (words) node.append(a.line.old ? soft(`${ago(a.line.at, now)} ago: ${words}`) : make('p', '', words));
  else if (a.unreadable) node.append(soft('Bullpen could not read what it did.'));
  else if (a.state === 'working' && a.activity) node.append(soft(a.activity));
  else if (a.state === 'open') node.append(soft(a.activity ?? 'It does not say what it is doing.'));
  const small = [a.project, a.helpers && count(a.helpers, 'chudling')].filter(Boolean).join(', ');
  if (small) node.append(soft(small));
  return node;
}

const agentList = (agents, now, onPick) => make('div', 'list', ...agents.map((a) => agentNode(a, now, onPick)));

function projectNode(p, byId, now) {
  const team = p.agents.map((id) => byId.get(id)), node = make('div', `one${p.needs ? ' need' : p.working ? ' busy' : ''}`);
  const parts = [p.needs && `${p.needs} need${p.needs === 1 ? 's' : ''} you`, p.working && `${p.working} working`, count(team.length, 'agent')];
  node.append(nameRow(p.name, parts.filter(Boolean).join(', ')));
  const only = team.length === 1 && team[0].line ? { text: lineWords(team[0].line), at: team[0].line.at, old: team[0].line.old } : null;
  const line = p.line ?? only;
  if (line?.text) node.append(line.old ? soft(`${ago(line.at, now)} ago: ${line.text}`) : make('p', '', line.text));
  node.append(soft(team.map((a) => a.name).join(', ')));
  return node;
}

function eventWords(e, now) {
  return `${when(e.at, now)}: ${HAPPENED[e.kind]}${e.note ? `. ${full(e.note)}` : ''}`;
}

function awayNodes({ since, upto, agents, gaps, problem }, now, { onPick, onSeen }) {
  const nodes = [make('h3', '', `Since you last looked, ${when(since, now)}`)];
  if (problem) nodes.push(make('p', 'bad', problem));
  const rows = agents.map((a) => {
    const node = make('div', `one${a.state === 'waiting' ? ' need' : a.events[0].kind === 'failed' ? ' failed' : ''}`);
    node.append(nameRow(a.name, a.state === null ? 'Not here now' : `${STATES[a.state]} now`, onPick && a.state !== null && (() => onPick(a.id))));
    node.append(...a.events.slice(0, MOST_EVENTS).map((e) => make('p', '', eventWords(e, now))));
    if (a.events.length > MOST_EVENTS) node.append(soft(`And ${a.events.length - MOST_EVENTS} more before that.`));
    return node;
  });
  nodes.push(rows.length ? make('div', 'list', ...rows) : soft('Nobody finished, asked or failed.'));
  // Without this, "nobody finished" would claim more than Bullpen can know.
  if (gaps.length) nodes.push(soft(`Bullpen was not looking ${gaps.map(([from, to]) => `from ${when(from, now)} to ${when(to, now)}`).join(', ')}. What began and ended in that time is not here.`));
  if (onSeen && (rows.length || gaps.length || problem)) nodes.push(make('div', 'acts', key("I've seen this", () => onSeen(upto))));
  return make('div', 'list', ...nodes);
}

function helperNode(r) {
  const words = r.say ?? r.error ?? 'Called back before it could report.';
  const node = make('div', `one${r.state === 'failed' ? ' failed' : ''}`, nameRow(r.name, r.new ? 'New' : ''), make('p', '', words));
  for (const f of r.findings) {
    node.append(make('p', '', f.title), soft(`${f.file}, line ${f.line}${f.exists ? '' : '. Bullpen could not find that line, so check this first'}`), soft(f.detail));
  }
  node.append(soft(r.state === 'working' ? `${r.place}, still looking` : r.place));
  return node;
}

function usageNode(i, now) {
  const right = i.problem ? 'not readable' : i.amount ?? (i.left === undefined ? 'just reset' : `${Math.round(i.left)}% left`);
  const node = make('div', '', nameRow(i.name, right));
  if (i.left !== undefined) {
    const bar = make('div', 'bar', make('i', i.left <= 10 ? 'out' : i.left <= 30 ? 'low' : ''));
    bar.firstChild.style.width = `${i.left}%`;
    node.append(bar);
  }
  const note = [i.note, i.resets && `Resets ${when(i.resets, now)}`, i.at && `Reported ${when(i.at, now)}`].filter(Boolean).join('. ');
  if (note) node.append(soft(note));
  return node;
}

function summaryNodes({ busy, error, missing }, { onWrite, onStop }) {
  const nodes = [];
  if (error) nodes.push(make('p', 'bad', `The summary is missing for ${missing ? count(missing, 'agent') : 'some'}. ${full(error)} What you see here is what Bullpen knows without it.`));
  if (busy) nodes.push(make('div', 'acts', soft('Writing the summary. This can take a minute.'), ...(onStop ? [key('Stop', onStop)] : [])));
  else if (missing && onWrite) nodes.push(make('div', 'acts', key(error ? 'Try again' : 'Write the summary', onWrite), soft(`${count(missing, 'agent')} without a new line. Uses your Claude plan.`)));
  return nodes;
}

export function reportNodes(facts, on = {}) {
  const { at: now, agents, projects, away, helpers, usage, unread, summary } = facts;
  const byId = new Map(agents.map((a) => [a.id, a])), need = agents.filter((a) => a.why), rest = agents.filter((a) => !a.why);
  const nodes = [make('h3', '', headline(agents))];
  if (unread.length) nodes.push(make('p', 'bad', `Bullpen could not read ${unread.join(' and ')} fully, so someone may be missing here.`));
  if (need.length) nodes.push(agentList(need, now, on.onPick));
  nodes.push(...summaryNodes(summary, on), awayNodes(away, now, on));
  if (rest.length) nodes.push(fold(need.length ? 'Everyone else' : 'Everyone', String(rest.length), agentList(rest, now, on.onPick)));
  if (projects.length) nodes.push(fold('By project', String(projects.length), make('div', 'list', ...projects.map((p) => projectNode(p, byId, now)))));
  const fresh = helpers.filter((r) => r.new).length;
  nodes.push(fold('What the chudlings found', fresh ? `${helpers.length}, ${fresh} new` : String(helpers.length), helpers.length ? make('div', 'list', ...helpers.map(helperNode)) : soft('No reports yet.')));
  nodes.push(fold('Usage left', '', usage ? make('div', 'list', ...(usage.length ? usage.map((i) => usageNode(i, now)) : [soft('No usage figures.')])) : soft('Reading usage.')));
  return [make('div', 'report', ...nodes)];
}
