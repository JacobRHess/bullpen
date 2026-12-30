// What a worker's state looks like in words and pictures. Shared, so office, list and light always agree.
const MINUTE = 60e3, FRESH = 10 * MINUTE, ASLEEP = 24 * 60 * MINUTE;
const WORDS = { working: 'Working', holding: 'Working', waiting: 'Needs you', open: 'Open' };

// waiting and open as reported; working is "holding" if its own turn is over and something it started still
// runs; idle splits by age into done, idle and asleep.
export function lookOf(w, now) {
  if (w.state === 'working' && w.still) return 'holding';
  if (WORDS[w.state]) return w.state;
  if (w.state !== 'idle') throw new Error(`Unknown worker state: ${w.state}`);
  if (!w.since) return 'idle';
  const quiet = now - w.since;
  return quiet > ASLEEP ? 'asleep' : quiet < FRESH ? 'done' : 'idle';
}

// Its source could not be read, so this is how it was when it was last seen.
export const isStale = (w) => w.stale !== undefined;

export function ago(ms, now) {
  const m = Math.floor((now - ms) / MINUTE);
  return m < 1 ? 'under 1m' : m < 60 ? `${m}m` : m < 1440 ? `${Math.floor(m / 60)}h` : `${Math.floor(m / 1440)}d`;
}

export function statusText(w, now) {
  const look = lookOf(w, now);
  if (isStale(w)) return `Not seen for ${ago(w.stale, now)}`;
  if (w.activity) return w.activity;
  if (WORDS[look]) return WORDS[look];
  if (!w.since) return 'Idle';
  return `${look === 'asleep' ? 'Asleep, idle' : 'Idle'} ${ago(w.since, now)}`;
}

/** Load and memory of the graphics card in words, or that it does not answer. */
export function gpuWords({ gpu, gpu_silent }) {
  if (!gpu) return [gpu_silent ? 'GPU not answering' : 'No GPU figures', ''];
  return [`GPU ${gpu.util}%`, `${(gpu.used / 1024).toFixed(1)} of ${(gpu.total / 1024).toFixed(0)} GB`];
}

/** The page that can send has a new address at every start, so this tab never comes back. */
export const lostWords = (sends) => `Lost contact with the bullpen server. ${sends ? 'Start it again and use the page that it opens. This one stays closed.' : 'Start it again to reopen the office.'}`;
