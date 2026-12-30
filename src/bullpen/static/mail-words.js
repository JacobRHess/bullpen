// What the mail between agents is called in words. Nothing here touches the page.
import { ago } from './status.js';

const KINDS = { claude: 'Claude Code', codex: 'Codex', opencode: 'OpenCode' }, NAMED = 3, SAME_MS = 2000;

const clock = (at) => new Date(at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
const day = (at) => new Date(at).toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' });
export const when = (at, now = Date.now()) => (day(at) === day(now) ? clock(at) : `${day(at)}, ${clock(at)}`);
export const where = (p) => [KINDS[p.kind] ?? 'an agent', p.project, p.computer].filter(Boolean).join(', ');
export const plural = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;

export function named(names) {
  const shown = names.length > NAMED + 1 ? [...names.slice(0, NAMED), `${names.length - NAMED} more`] : names;
  return shown.length < 2 ? shown.join('') : `${shown.slice(0, -1).join(', ')} and ${shown.at(-1)}`;
}

/** Where a message is by now, from what the logs of both computers say. */
export function fate(message, now) {
  const of = (what) => message.steps.findLast((s) => s.what === what);
  const read = of('read'), failed = of('failed'), woke = of('woke'), held = of('held');
  if (read) return `Read ${when(read.at, now)}`;
  if (failed) return `Not delivered. ${failed.why}`;
  if (woke) return `Not read yet. Woken ${when(woke.at, now)}`;
  if (held) return `Not read yet, and not woken. ${held.why}`;
  if (message.to.computer !== message.from.computer && !of('carried')) return `Waits to be carried to ${message.to.computer}`;
  return 'Not read yet';
}

export const more = (minutes) => (minutes === 60 ? 'Another hour' : `Another ${minutes} minutes`);

/** What an ask says: a line for the yellow bar, and the whole of it for the mail window and the system notice. */
export function askWords(ask, now = Date.now()) {
  if (ask.why === 'changed') return { line: 'The record of the mail was changed', whole: ask.text };
  const who = named(ask.names), long = ago(ask.since, now), said = plural(ask.messages, 'message');
  const talked = `They have written ${said} since ${when(ask.since, now)}, ${long} ago.`;
  if (ask.why === 'soon') return { line: `${who} may write for ${plural(Math.max(1, Math.ceil(ask.left / 6e4)), 'more minute')}`, whole: `${talked} Then their mail stops, unless you allow more.` };
  if (ask.why === 'row') return { line: `${who} want to write more`, whole: `${talked} Two of them have answered each other 8 times in a row and wait for you.` };
  return { line: `${who} want to write more`, whole: `${talked} Their time is over, so nobody of them can send mail and nobody is woken.` };
}

/** The state of one conversation, or nothing for one that ended by itself. */
export function talkWords(talk) {
  if (!talk) return '';
  if (talk.stopped) return 'You stopped it. Nobody in it can write.';
  if (talk.over) return 'Their time is over. Nobody in it can write until you allow more.';
  return `They may write for ${plural(Math.max(1, Math.ceil(talk.left / 6e4)), 'more minute')}.`;
}

/** The messages as threads, the one with the newest message first. What you wrote to several at once is one entry. */
export function threadsOf(messages) {
  const threads = new Map();
  for (const m of [...messages].reverse()) {
    let t = threads.get(m.thread);
    if (!t) threads.set(m.thread, (t = { key: m.thread, people: new Map(), entries: [], last: 0 }));
    const twin = m.from.kind === 'user' && t.entries.find((e) => e[0].from.kind === 'user' && e[0].text === m.text && Math.abs(e[0].at - m.at) < SAME_MS);
    if (twin) twin.push(m); else t.entries.push([m]);
    for (const p of [m.from, m.to]) if (p.kind !== 'user' && p.kind !== 'bullpen') t.people.set(p.address ?? `unknown ${p.computer}`, p);
    t.last = m.at;
  }
  return [...threads.values()].sort((a, b) => b.last - a.last);
}

/** What stands at the desk of one agent about its mail, in the shape that talk.js uses for a letter. */
export function deskMail(mail, id) {
  const ask = mail?.asks?.find((a) => a.workers.includes(id)), unread = mail?.unread?.[id];
  if (ask) return { words: ask.why === 'soon' ? 'Its mail stops soon' : 'Its mail waits for you', bad: true };
  return unread ? { words: `${plural(unread, 'letter')} not read` } : null;
}
