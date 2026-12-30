// What the council's figures mean, in words. No page and no drawing, so it can be tested by itself.
import { lookFor } from './characters.js';
import { RAMP } from './palette.js';
import { spans } from './prose.js';

const RUNNING = new Set(['answering', 'judging', 'writing']), STATES = new Set([...RUNNING, 'done', 'failed', 'stopped']);
const KINDS = new Set(['claude', 'codex', 'opencode', 'ollama']);
const ROBES = [RAMP.blue, RAMP.gold, RAMP.violet, RAMP.green, RAMP.red, RAMP.teal, RAMP.clay];

export const isRunning = (c) => RUNNING.has(c.state);
const FEWEST = 2, USUAL = 3, KEPT = 5;
const isObject = (v) => typeof v === 'object' && v !== null && !Array.isArray(v);
export const isOut = (m) => Boolean(m.error) || m.state === 'failed' || m.state === 'stopped';

const STAGES = { answers: 'answering', judging: 'judging', chair: 'writing' };

/** council.py keeps members under letters and one council at a time. The page wants ids, one state and a list. */
export function readCouncils(raw) {
  if (!isObject(raw) || !('now' in raw) || !allObjects(raw.members)) return raw;
  const { now, members, limits } = raw;
  return {
    looking: raw.looking, missing: raw.missing, projects: raw.projects, saved: raw.saved, chair: raw.chair && { name: raw.chair.name, upTo: raw.chair.up_to_usd },
    available: members.map((m) => ({ id: m.id, name: m.name, kind: m.kind, note: m.uses, default: m.default, asksForFiles: m.asks_for_files, upTo: m.up_to_usd })),
    limits: isObject(limits) ? { letters: limits.question, least: limits.least, most: limits.most, mostLocal: limits.most_local, minutes: limits.minutes } : limits,
    councils: now === null ? [] : [canRead(now) ? readOne(now) : null],
  };
}

const allObjects = (v) => Array.isArray(v) && v.every(isObject), allText = (v) => Array.isArray(v) && v.every((x) => typeof x === 'string');
const maybe = (v, fits) => v === undefined || v === null || fits(v);
const isText = (v) => typeof v === 'string', isNumber = (v) => typeof v === 'number';

/** Whether council.py's council has everything that readOne() takes from it. wrongCouncils() looks at the result. */
const canRead = (c) => isObject(c) && allObjects(c.members) && allText(c.notes) && maybe(c.ranking, allObjects) && maybe(c.final, isObject) && maybe(c.chair, isObject)
  && c.members.every((m) => maybe(m.verdict, (v) => isObject(v) && (v.state !== 'judged' || (allText(v.ranking) && allObjects(v.notes)))));

function readOne(c) {
  const id = (letter) => c.members.find((m) => m.letter === letter)?.id ?? letter, place = new Map((c.ranking ?? []).map((r) => [r.id, r]));
  const voted = c.members.filter((m) => m.verdict?.state === 'judged'), silent = c.members.filter((m) => m.verdict?.state === 'failed');
  return {
    id: c.id, question: c.question, project: c.project, at: c.started, ended: c.ended, cost_usd: c.cost_usd, saved: c.saved,
    stopping: c.stopping, state: c.state === 'running' ? STAGES[c.stage] : c.state === 'partly' ? 'done' : c.state,
    minutes: ((c.ended ?? Date.now()) - c.started) / 60e3,
    members: c.members.map((m) => ({ id: m.id, name: m.name, kind: m.kind, letter: m.letter, state: m.state, answer: m.answer, partial: m.partial, doing: m.doing, error: m.error, rank: place.get(m.id)?.place ?? null })),
    judgements: voted.map((m) => ({ by: m.id, order: m.verdict.ranking.map(id), why: m.verdict.notes[0]?.good ?? '', notes: m.verdict.notes.map((n) => ({ ...n, id: id(n.letter) })) })),
    verdict: c.final?.answer ?? null, agreed: c.final?.agreed ?? [], disagreed: c.final?.disagreed ?? [], by: c.chair?.name,
    notes: [...c.notes, ...silent.map((m) => `${m.name} did not vote. ${m.verdict.error}`), ...(c.chair?.error ? [`The verdict was not written. ${c.chair.error}`] : [])],
  };
}

/** What is wrong with an answer of the server, or ''. The page must not half draw what it cannot read. */
export function wrongCouncils(data) {
  if (!isObject(data)) return 'no council at all';
  if (!Array.isArray(data.available) || !data.available.every((m) => isObject(m) && typeof m.id === 'string' && typeof m.name === 'string' && KINDS.has(m.kind))) return 'a list of members this page cannot read';
  if (!Array.isArray(data.councils) || !data.councils.every(fitsPage)) return 'councils this page cannot read';
  if (!maybe(data.missing, allObjects) || !maybe(data.projects, allText) || !maybe(data.saved, allObjects)) return 'lists this page cannot read';
  return isObject(data.limits) ? '' : 'no limits for the council';
}

const fitsPage = (c) => isObject(c) && isText(c.id) && isText(c.question) && STATES.has(c.state)
  && allObjects(c.members) && c.members.every((m) => isText(m.id) && isText(m.name) && KINDS.has(m.kind) && maybe(m.answer, isText))
  && allObjects(c.judgements) && c.judgements.every((j) => allText(j.order) && maybe(j.why, isText) && maybe(j.notes, allObjects))
  && maybe(c.verdict, isText) && maybe(c.cost_usd, isNumber) && maybe(c.minutes, isNumber) && [c.agreed, c.disagreed, c.notes].every((v) => maybe(v, allText));

/** Councils that the page has read stay readable when the server no longer has them, as after a restart. */
export function keepLost(before, next, now) {
  const lost = before.filter((c) => !next.councils.some((x) => x.id === c.id)).map((c) => {
    const saved = next.saved ? Boolean(c.saved) && next.saved.some((s) => s.id === c.id) : c.saved;
    if (!isRunning(c)) return { ...c, saved };
    return { ...c, saved, state: 'failed', stopping: false, lost: true, ended: now, notes: [...(c.notes ?? []), 'Bullpen was restarted, or lost this council in another way, so it could not go on. What had come in stays here until you reload this page.'] };
  });
  return { ...next, councils: [...lost.slice(-KEPT), ...next.councils] };
}

/** Its provider may keep what it gets, so it gets no project files without the user's word. */
export const isCloud = (m) => m.asksForFiles ?? m.kind === 'opencode';

/** Who is ticked at first: whom the server says, or one of each kind if it names nobody. A project never adds anybody. */
export function usual(available, project = false) {
  let picked = available.filter((m) => m.default);
  if (!picked.length) picked = available.filter((m, i) => available.findIndex((x) => x.kind === m.kind) === i).slice(0, USUAL);
  if (picked.length < FEWEST) picked = [...picked, ...available.filter((m) => m.kind === 'claude' && !picked.includes(m))].slice(0, FEWEST);
  return picked.filter((m) => !project || !isCloud(m)).map((m) => m.id);
}

/** The state of a council in a few words. */
export function progress(c) {
  if (c.stopping && isRunning(c)) return 'Stopping. Waiting for the members to end';
  const all = c.members.length, answered = c.members.filter((m) => m.answer).length, lost = c.members.filter(isOut).length;
  if (c.state === 'answering') return answered || lost ? `${answered} of ${all} have answered${lost ? `, ${lost} dropped out` : ''}` : 'They are thinking';
  if (c.state === 'judging') return `Voting, ${c.judgements.length} of ${answered} votes are in`;
  return { writing: 'Writing the verdict', done: c.verdict ? 'The verdict is in' : 'Over, without a verdict', failed: 'The council broke off', stopped: 'You stopped the council' }[c.state];
}

const squash = (text) => text.replace(/\s+/g, ' ').trim();

/** The start of an answer, cut at a word. Only what is surely Markdown goes: "- 40", "> 100" and "2**10" stay. */
export function gist(text, most = 110) {
  const words = text.replace(/```[\s\S]*?(```|$)/g, ' ').replace(/^[ \t]*(#{1,6}[ \t]+|[-*+][ \t]+(?![\s\d])|([-*_])\2{2,}[ \t]*$)/gm, '');
  const plain = squash(spans(words).map(([, bit]) => bit).join('')) || squash(text.replace(/```[^\n`]*\n?/g, ' ')) || squash(text);
  if (plain.length <= most) return plain;
  const cut = plain.slice(0, most), space = cut.lastIndexOf(' ');
  return `${cut.slice(0, space > most / 2 ? space : most).replace(/[\s,.;:]+$/, '')}…`;
}

/** How many put each member first. */
export function firsts(c) {
  const votes = new Map();
  for (const { order } of c.judgements) if (order.length) votes.set(order[0], (votes.get(order[0]) ?? 0) + 1);
  return votes;
}

export const stamp = (c) => new Date(c.at).getTime() || 0;
/** The one at the table: a running one, or else the newest. */
export const latest = (councils) => councils.findLast(isRunning) ?? [...councils].sort((a, b) => stamp(a) - stamp(b)).at(-1);

const dressed = new Map();
/** A member looks the same at the table and in the panel. */
export function outfit(id) {
  if (!dressed.has(id)) {
    const robe = ROBES[dressed.size % ROBES.length], look = lookFor(id);
    // Only the winner wears a crown.
    dressed.set(id, { robe, look: { ...look, hat: look.hat === 'crown' ? 'none' : look.hat, accent: robe, team: robe } });
  }
  return dressed.get(id);
}

/** Breaks text into at most `most` lines. The last one ends in dots if something is left. */
export function wrap(text, width, measure, most) {
  const words = text.split(' '), rows = [''];
  for (const word of words) {
    const longer = rows.at(-1) ? `${rows.at(-1)} ${word}` : word;
    if (measure(longer) <= width) { rows[rows.length - 1] = longer; continue; }
    if (rows.length === most) {
      let last = rows.pop();
      while (last && measure(`${last}…`) > width) last = last.slice(0, -1);
      return [...rows, `${last.replace(/[\s…]+$/, '')}…`];
    }
    let rest = word;
    if (rows.at(-1)) rows.push('');
    while (rest.length > 1 && measure(rest) > width) rest = rest.slice(0, -1);
    rows[rows.length - 1] = rest;
  }
  return rows;
}
