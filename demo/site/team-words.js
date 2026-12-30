// What a hired team looks like in words and colours. No page needed, so the board, the panel and the tests share it.
import { RAMP, STATUS } from './palette.js';

export const TOOLS = { claude: 'Claude Code', codex: 'Codex', opencode: 'OpenCode' };
export const PLANS = { claude: 'Claude', codex: 'Codex', opencode: 'OpenCode' };
export const MOST = 5, FEWEST = 2, MOST_TEAMS = 2, MOST_SHARED = 3;

// What each state is called in the panel and, shorter, on the blackboard.
const STATES = {
  waiting: { long: 'Needs you', short: 'needs you', color: STATUS.waiting },
  at_door: { long: 'Look at its window', short: 'look at its window', color: STATUS.waiting },
  failed: { long: 'Could not start', short: 'did not start', color: RAMP.red[4] },
  working: { long: 'Working', short: 'working', color: STATUS.working },
  running: { long: 'Its window is open', short: 'window open', color: STATUS.open },
  idle: { long: 'Stopped without saying it is done', short: 'idle', color: STATUS.idle },
  done: { long: 'Says it is done', short: 'says done', color: RAMP.paper[4] },
  not_started: { long: 'Not started', short: 'not started', color: STATUS.idle },
  closed: { long: 'Its window is closed', short: 'closed', color: STATUS.idle },
  stopped: { long: 'Stopped', short: 'stopped', color: STATUS.idle },
};
const ORDER = Object.keys(STATES);
const GONE = ['failed', 'not_started', 'closed', 'stopped'], ENDED = ['done', 'idle', 'closed'];

export function stateOf(part) {
  const found = STATES[part.state];
  if (!found) throw new Error(`Unknown state of a team part: ${part.state}`);
  return found;
}

export function stateWords(project, part) {
  if (part.state === 'not_started' && project.opening) return 'Waits for the first window';
  const words = stateOf(part).long;
  if (part.why && part.state === 'idle') return part.why;
  return part.why && part.state === 'failed' ? `${words}: ${part.why}` : words;
}

/** The parts with those that need the user first. */
export const byNeed = (parts) => [...parts].sort((a, b) => ORDER.indexOf(a.state) - ORDER.indexOf(b.state));
export const calling = (parts) => parts.filter((p) => ['waiting', 'at_door', 'failed'].includes(p.state));
export const windows = (parts) => parts.filter((p) => !GONE.includes(p.state));
export const canJoin = ({ parts, joined }) => !joined && parts.length > 1 && parts.every((p) => ENDED.includes(p.state));
export const canAdd = ({ parts, mode }) => parts.filter((p) => !['failed', 'closed', 'stopped'].includes(p.state)).length < (mode === 'shared' ? MOST_SHARED : MOST);
export const canStartRest = ({ parts, opening }) => !opening && parts.some((p) => ['failed', 'not_started'].includes(p.state));

export const agents = (n) => `${n} ${n === 1 ? 'agent' : 'agents'}`;

/** "2 working, 1 needs you", those who need the user first. */
export function tally(parts) {
  return ORDER.flatMap((state) => {
    const n = parts.filter((p) => p.state === state).length;
    const words = state === 'waiting' ? `need${n > 1 ? '' : 's'} you` : state === 'at_door' ? `need${n > 1 ? '' : 's'} a look` : STATES[state].short;
    return n ? [`${n} ${words}`] : [];
  }).join(', ');
}

/** What it costs, said for the tools that are in the team. */
export function planWords(parts) {
  const names = [...new Set(parts.map((p) => PLANS[p.tool] ?? p.tool))];
  const list = names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names.at(-1)}` : names[0];
  return `Uses your ${list} plan${names.length > 1 ? 's' : ''}, and so do the helpers they start.`;
}

export function togetherWords({ mode, parts }) {
  const joiner = parts.find((p) => p.joins);
  if (mode === 'shared') return 'They all work in the same folder, each on its own files.';
  return joiner ? `${joiner.role} puts the parts together at the end.` : 'Nobody puts the parts together yet.';
}

/** What the form says to the manager. It is an ordinary sentence, so the user can also type it. The number of agents
 *  comes last, because the manager goes by the last number of agents that it reads, and the wish can hold one too. */
export function sentence({ wish, folder = null, size = null, mix = false, beside = false }) {
  const words = wish.trim(), ends = /[.!?]$/.test(words);
  return `Start ${beside ? 'another' : 'a'} team for ${folder ?? 'this new project'}: ${words}${(mix || size) && !ends ? '.' : ''}${mix ? ' Use a mix of tools.' : ''}${size ? ` Hire ${agents(Number(size))}.` : ''}`;
}

/** Projects on the board that a new team can be sent to. A name is only offered if it is a plain folder name. */
export function foldersFor(topics, projects) {
  const taken = new Set(projects.map((p) => p.name));
  return (topics ?? []).filter((t) => t.project && /^[\w.-]+$/.test(t.name) && !taken.has(t.name)).map((t) => t.name).sort();
}

/** What the teams could not be read for, if anything. */
export const teamFault = (state) => state.errors?.['the team'] ?? '';

/**
 * While the server cannot read the teams it sends none, although their agents are still at work. Then the teams that
 * were there before stay, marked with the fault, as long as one of their windows may be open. `ended` has the ids of
 * those that the user stopped since.
 */
export function keepTeams(next, before, ended = new Set()) {
  const fault = teamFault(next);
  if (!fault || next.projects?.length || !before.length) return next;
  const here = new Map(next.workers.map((w) => [w.id, w])), marks = new Map();
  const projects = before.filter((p) => !ended.has(p.id)).map((p) => ({ ...p, unread: fault, parts: p.parts.map((x) => {
    if (!x.worker) return x;
    const w = here.get(x.worker);
    if (!w) return { ...x, worker: null, state: 'closed', why: '' };
    marks.set(w.id, { id: p.id, name: p.name, key: x.key, role: x.role, mark: p.mark });
    const known = w.state === 'idle' && ['idle', 'done'].includes(x.state);
    return known ? x : { ...x, why: '', state: ['waiting', 'working'].includes(w.state) ? w.state : 'running' };
  }) })).filter((p) => windows(p.parts).length);
  return { ...next, projects, workers: next.workers.map((w) => (marks.has(w.id) ? { ...w, project: marks.get(w.id) } : w)) };
}
