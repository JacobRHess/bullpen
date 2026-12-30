let token = 'demo';

export const ONLY_TO_LOOK = 'This page can only look. Press "Ask the manager" for one that can also act.';
/** The token of a page that Bullpen opened itself. Without one the server lets the page only look, and stop a council. */
export const allow = (its) => { token = its; };
export const mayAct = () => token !== null;

/** Asks the server to do something. Throws an Error whose message can be shown as it is. */
export async function post(path, body, patience = 15e3) {
  let r;
  try {
    r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Bullpen': '1', ...(token ? { 'X-Bullpen-Token': token } : {}) }, body: JSON.stringify(body), signal: AbortSignal.timeout(patience) });
  } catch (error) {
    throw new Error(error.name === 'TimeoutError' ? 'The bullpen server is slow to answer.' : 'Lost contact with the bullpen server.');
  }
  if (!r.ok) throw new Error(reason(await r.text()) || `The server answered ${r.status}.`);
  return r.json();
}

let opening = null;
/** For a page that can only look: Bullpen opens the one that can act in a new tab, with `show` open in it. Resolves to what to say here. */
export function openActing(show) {
  opening ??= post('/api/open', { show })
    .then(() => 'This page can only look, so one that can also act has opened in a new tab.', (error) => `This page can only look, and one that can act did not open. ${error.message}`)
    .finally(() => { opening = null; });
  return opening;
}

// Some of the server's refusals are plain words and some are JSON with a message.
function reason(text) {
  try { return JSON.parse(text).message; } catch { return text; }
}
