// What the chat in the brain view says, without a page.
// The user stopped it, or the answer stands in the conversation without Bullpen knowing which one it is.
const CALM = /^(You stopped it here|This conversation is open in two windows)/;
const CANCELLED = 'You stopped this message before it was sent.';

/** [how it stands, in words, whether that is bad] of a message. */
export function standing(m) {
  const said = m.message ? ` ${m.message}` : '';
  switch (m.result) {
    case 'sending': return [m.message || 'Sending', false];
    case 'waiting': return [m.lead ? `Waits for its lead, ${m.lead}. ${m.message}` : m.message, false];
    case 'queued': return [m.message || 'It has the message and reads it when its turn ends.', false];
    case 'sent': return [m.lead ? `Arrived at its lead, ${m.lead}` : 'Arrived', false];
    case 'ready': return [m.message, false];
    case 'unconfirmed': return [`It may not have arrived.${said}`, true];
    case 'skipped': return m.message === CANCELLED ? ['Cancelled. Nothing was sent.', false] : [`Not sent.${said}`, true];
    default: throw new Error(`a message with the result "${m.result}"`);
  }
}

const SKEW_MS = 120e3;
const plain = (text) => text.replace(/\s+/g, ' ').trim();
// What a lead is told for a subagent has a sentence around the user's words.
const RELAYED = /^The user has a message for your |This is also for your /;
const isIt = (told, m) => plain(told) === plain(m.text) || ((m.lead || m.about) && RELAYED.test(told) && plain(told).includes(plain(m.text)));

/** What stays of an id when a conversation is closed and opened again in another window. */
export const conversation = (id) => id.replace(/^((?:far:[^:]+:)?claude:[^:]+):\d+$/, '$1');

/**
 * The agent's own transcript and the messages sent from here as one conversation, in rows of {item} or {m, known, live}.
 * What the transcript shows already is left out of a message, and `known` says that its own words are. An {item} with
 * `state` is the user's own message there, and state says how it stands until its answer comes.
 * Items are {at, told, said, idle, live}: idle is only shown while there is nothing else, live is what goes on now.
 */
export function together(items, messages) {
  const story = messages.length ? items.filter((s) => !s.idle) : items, live = story.some((s) => s.live), used = new Set();
  const rows = story.map((item) => [{ item }]), first = [], end = [];
  const after = (test) => { const i = story.findIndex(test); return i < 0 ? end : i ? rows[i - 1] : first; };
  for (const m of messages) {
    // The same words can stand there twice. The nearest in time are the ones that went from here.
    const at = m.result !== 'sent' ? -1 : story.reduce((best, s, i) => (s.told !== undefined && !used.has(i) && s.at > m.at - SKEW_MS && isIt(s.told, m) && (best < 0 || Math.abs(s.at - m.at) < Math.abs(story[best].at - m.at)) ? i : best), -1);
    if (at < 0) {
      (m.result !== 'sent' && !m.replyDone ? end : after((s) => s.live || (m.replyDone && s.at > m.at))).push({ m, known: false, live });
      continue;
    }
    used.add(at);
    if (!m.replyDone && !m.reply && !m.ask) rows[at][0].state = live ? 'Arrived. It is at work on it.' : 'Arrived. Waiting for its answer.';
    const said = plain(story.slice(at + 1).map((s) => s.said ?? '').join(' '));
    if (m.reply ? said.includes(plain(m.reply)) : said || !m.replyDone) continue;
    after((s, i) => i > at && (s.live || s.told !== undefined)).push({ m, known: true, live });
  }
  return [first, ...rows, end].flat();
}

/** What the list says about a message that is over, while its chat is closed. Null for one that the user cancelled. */
export function mailOf(m) {
  if (m.reply) return { words: 'New answer', answer: true };
  if (m.result === 'skipped') return standing(m)[1] ? { words: 'Not sent', bad: true } : null;
  if (m.result === 'ready' || (m.result === 'sent' && CALM.test(m.message))) return null;
  return m.result === 'unconfirmed' ? { words: 'Not certain', bad: true } : { words: 'No answer', bad: true };
}

/** What helpers found for this one and it was not given yet, the newest first: [{report, number, title, where, detail}]. */
export function findsFor(reports, id) {
  // What somebody has done already need not be told as something to do.
  const done = new Set(reports.flatMap((r) => r.findings).filter((f) => f.work && f.source).flatMap((f) => [f.source, ...(f.also ?? [])]).map((s) => s.join(' ')));
  return reports.flatMap((r) => r.findings
    .map((f, number) => ({ report: r.id, number, title: f.title, where: whereOf(f), detail: f.detail, lead: f.helped ?? r.helped, over: Boolean(f.given || f.aside), work: Boolean(f.work), cut: Boolean(f.cut) }))
    .filter((f) => f.lead === id && !f.over && !done.has(`${f.report} ${f.number}`))).sort((a, b) => b.work - a.work);
}

export const whereOf = (f) => (f.work ? `${f.work.files.join(', ')}${f.work.count > f.work.files.length ? ' and more' : ''}. Not in your project yet` : f.file === 'its chat' ? 'From its chat' : `${f.file}, line ${f.line}${f.exists ? '' : '. Bullpen could not find that line, so check this first'}`);

/** How long the server finds this text. It counts whole characters, and turns a tab into four spaces. */
export const lengthOf = (text) => [...text.replaceAll('\r\n', '\n').replaceAll('\t', '    ').trim()].length;

/** The words in as many lines as fit. measure(text) is its width. */
export function wrap(text, width, most, measure) {
  // Characters that turn the direction of writing could make an answer read as something else.
  const words = text.replace(/[\p{Cc}\p{Cf}]/gu, ' ').replace(/[*`#]+/g, '').trim().split(/\s+/), lines = [''];
  for (const word of words) {
    const longer = lines.at(-1) ? `${lines.at(-1)} ${word}` : word;
    if (measure(longer) <= width || !lines.at(-1)) lines[lines.length - 1] = longer; else lines.push(word);
    if (lines.length > most) break;
  }
  const cut = lines.length > most, shown = lines.slice(0, most);
  return shown.map((line, i) => {
    let s = line, more = cut && i === most - 1;
    if (!more && measure(s) <= width) return s;
    while (s && measure(`${s}…`) > width) s = s.slice(0, -1);
    return `${s.trimEnd()}…`;
  });
}
