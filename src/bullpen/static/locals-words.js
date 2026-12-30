// What the local AIs and the table talk are called in words. Nothing here touches the page.

const listed = (names) => (names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names.at(-1)}` : names[0] ?? '');
export const plural = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;
export const more = (minutes) => (minutes === 60 ? 'Another hour' : `Another ${minutes} minutes`);
export const minutesLeft = (seconds) => (seconds < 60 ? 'less than a minute' : plural(Math.floor(seconds / 60), 'minute'));
const seconds = (n) => (n < 90 ? plural(Math.max(1, Math.round(n)), 'second') : plural(Math.round(n / 60), 'minute'));

/** What a message to this model means now, as sentences. `before` is Chip.before of the server. */
export function beforeWords(before, model, computer) {
  const out = [], busy = before.there.filter((m) => m.busy).map((m) => m.model);
  if (before.loaded) out.push(`${model} is loaded on ${computer}.`);
  else {
    out.push(`${model} is not loaded. It is ${before.gb} GB large${before.free_gb === null ? '' : `, and ${computer} has ${before.free_gb} GB free for it`}.`);
    out.push(before.last ? `Loading took ${seconds(before.last.seconds)} last time.` : 'Bullpen has not loaded it yet, so it cannot say how long that takes.');
    out.push(before.there.length ? `Loaded now: ${listed(before.there.map((m) => `${m.model} (${m.gb} GB)`))}.` : 'No other model is loaded there.');
    if (before.full) out.push('It does not fit into the free memory, so it cannot be loaded now.');
    if (before.goes.length) out.push(`${listed(before.goes)} ${before.goes.length === 1 ? 'leaves' : 'leave'} the memory for it.`);
    if (before.may.length) out.push(`Ollama may also take ${listed(before.may)} out of the memory by itself.`);
    if (before.stuck.length) out.push(`${listed(before.stuck)} is at work, and this waits until that is done.`);
    if (before.slow) out.push('Only a part of it fits on the graphics chip, so it is slow.');
  }
  if (before.speaker) out.push(`${before.speaker} has the turn there now.`);
  else if (busy.length && !before.stuck.length) out.push(`${listed(busy)} is answering now.`);
  if (before.picture) out.push(before.gate ? 'ComfyUI makes a picture there. The gate decides whether that or you go first.' : 'ComfyUI makes a picture there now.');
  if (before.chip !== null && before.chip >= 50) out.push(`The graphics chip is ${before.chip}% busy.`);
  return out;
}

/** What goes with a press on "Load it and send": exactly what the user could read. */
export const loadOf = (before, model) => (before && !before.loaded ? { model, goes: before.goes } : null);

export function tableWords(t) {
  const who = t.seats?.find((s) => s.id === t.speaking)?.label;
  if (t.state === 'asks') return 'Its time is over. It waits for you.';
  if (t.state === 'summing') return `${t.chair ?? 'Somebody'} sums it up`;
  if (t.state === 'paused') return who ? `Pauses after ${who}` : 'Paused';
  if (t.state === 'talking') return `${who ? `${who} speaks` : 'Next one'}. Round ${t.round} of ${t.rounds}, ${minutesLeft(t.left)} left`;
  return t.state === 'done' ? 'The talk is over' : t.state === 'failed' ? 'The talk ended with an error' : 'You ended the talk';
}

/** The line over the office, or nothing. */
export function stripWords(t, seen) {
  if (!t) return '';
  if (t.state === 'asks') return 'The table talk waits for you. Its time is over';
  if (t.needs) return `The table talk waits for you. ${t.note}`;
  if (t.state === 'paused') return 'The table talk is paused';
  if (t.active) return t.soon ? `The table talk has ${minutesLeft(t.left)} left. Then it asks you` : `Table talk: ${listed(t.names)}, ${minutesLeft(t.left)} left`;
  return seen === t.id ? 'The table talk is over' : '';
}

export const costWords = (t) => (t.up_to_usd ? `Claude used $${t.cost_usd.toFixed(2)} of at most $${t.up_to_usd.toFixed(2)}${t.untold ? `, and ${plural(t.untold, 'call')} did not tell ${t.untold === 1 ? 'its' : 'their'} cost` : ''}.` : '');

/** What the page has with what the server sent after it. Empty if they do not fit together, so that all is asked for. */
export function joinEntries(had, found, count) {
  const all = [...had.slice(0, found[0]?.n ?? count), ...found];
  return all.length === count ? all : [];
}

export const MOST_READ = 11_000, MOST_FILES = 3;
export const fileProblem = (file, have) => (have >= MOST_FILES ? `At most ${MOST_FILES} files at once.` : file.size > 200_000 ? `${file.name} is too large. A file can have 200 KB.` : '');
