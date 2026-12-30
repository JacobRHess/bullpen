const VIEW_MS = 45_000;
const REPLY_MS = 90_000;
const SETTLE_MS = 500;
const MAX_TEXT = 4000;
const KINDS = ['permission', 'question', 'composer', 'busy', 'unknown'];

// Anything that is neither a plain yes nor a no is shown as lasting, so an unfamiliar wording errs that way.
const ONE_TIME = /^(yes|yes, proceed|yes, just this once|yes, (and )?manually approve edits)( \(\w+\))?$/i;
const REFUSAL = /^no\b/i;

const CSS = `
* { box-sizing: border-box; }
[hidden] { display: none !important; }
dialog { --ink: #1d1621; --deep: #110c14; --wall: #2a2030; --lift: #3a2d42; --pick: #523f5e; --edge: #6b5577; --text: #efe3d0; --soft: #c3aebf; --bright: #ffe9a8; --waiting: #ffd166; --working: #8fe0a8; --bad: #8e3a48;
  width: min(660px, calc(100vw - 32px)); max-width: none; max-height: calc(100dvh - 48px); padding: 0; border: 4px solid var(--deep); overflow: hidden;
  background: var(--wall); color: var(--text); font: 22px/1.15 VT323, monospace; text-align: left; }
dialog[open] { display: flex; flex-direction: column; }
dialog::backdrop { background: rgb(17 12 20 / .75); }
h2, h3, p { margin: 0; font-weight: 400; }
:focus-visible { outline: 3px solid var(--bright); outline-offset: 2px; }
h2:focus, h3:focus { outline: none; }
header { flex: none; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 14px; border-bottom: 4px solid var(--deep); }
h2 { font-size: 26px; overflow-wrap: anywhere; max-height: 2.4em; overflow: hidden; }
main { min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 14px; scrollbar-color: var(--edge) var(--deep); }
main > * + * { margin-top: 14px; }
h3 { font-size: 24px; overflow-wrap: anywhere; }
p { overflow-wrap: anywhere; }
.soft { color: var(--soft); font-size: 20px; }
.note { padding: 8px 12px 10px; border-left: 8px solid var(--edge); background: var(--ink); }
.note.good { border-color: var(--working); }
.note.warn { border-color: var(--waiting); }
.note.bad { border-color: var(--bad); }
.note p { margin-top: 4px; }
.screen { padding: 10px 12px; background: var(--deep); border: 3px solid var(--ink); font: 15px/1.4 "Cascadia Mono", Consolas, "DejaVu Sans Mono", Menlo, monospace; white-space: pre-wrap; overflow-wrap: anywhere; }
.screen.tail { max-height: 38dvh; overflow-y: auto; scrollbar-color: var(--edge) var(--deep); }
.screen div { min-height: 1.4em; }
.screen .rule { white-space: pre; overflow: hidden; color: var(--edge); }
.key { min-height: 44px; padding: 7px 14px 10px; border: 3px solid var(--deep); border-radius: 0; background: var(--lift); box-shadow: inset 0 3px var(--edge), inset 0 -3px var(--ink); color: inherit; font: inherit; text-align: left; cursor: pointer; overflow-wrap: anywhere; -webkit-tap-highlight-color: transparent; }
.key:hover { background: var(--pick); }
.key:active { box-shadow: inset 0 3px var(--ink); }
.shut { flex: none; width: 44px; padding: 0; display: grid; place-items: center; }
.shut svg { width: 14px; height: 14px; fill: currentColor; shape-rendering: crispEdges; }
.options { display: grid; gap: 10px; }
.options .key { width: 100%; }
.row { display: block; }
.options small { display: block; margin-top: 2px; color: var(--soft); font-size: 19px; }
.options [role=checkbox] { display: grid; grid-template-columns: 20px minmax(0, 1fr); gap: 12px; }
.options [role=checkbox]::before { content: ""; width: 20px; height: 20px; margin-top: 2px; background: var(--deep); border: 3px solid var(--soft); }
.options [role=checkbox][aria-checked=true]::before { background: var(--working); border-color: var(--deep); }
.lasting { padding: 10px 12px 12px; border: 3px dashed var(--waiting); }
.lasting > p { color: var(--waiting); margin-bottom: 10px; }
.lasting .key { background: #4a3a22; box-shadow: inset 8px 0 var(--waiting); padding-left: 22px; }
.lasting .key:hover { background: #5f4a2a; }
label { display: block; margin-bottom: 6px; }
textarea { display: block; width: 100%; min-height: 104px; padding: 8px 10px; border: 3px solid var(--deep); border-radius: 0; background: var(--ink); color: inherit; font: inherit; resize: vertical; }
.send { display: flex; align-items: center; gap: 14px; margin-top: 10px; }
@media (max-width: 800px) {
  dialog { width: 100vw; max-height: 100dvh; margin: auto 0 0; border-width: 4px 0 0; }
  .screen { font-size: 13px; }
}
@media (pointer: coarse) { .hint { display: none; } }
`;

const KEPT = 'bullpen-token';
/** The panel that the link of this page asks for, or null. */
export let wanted = null;

// Bullpen opens the page with a key in the address that works once. Returns the token it buys, the token kept by
// this tab from before a reload, or null for a page that Bullpen did not open for answering.
export async function claimToken() {
  const asked = new URLSearchParams(location.hash.slice(1)), key = asked.get('key');
  if (document.documentElement.dataset.phone) return (await post('', 'open', {}, VIEW_MS)).token;
  if (!key) return sessionStorage.getItem(KEPT);
  wanted = asked.get('show');
  history.replaceState(null, '', location.pathname + location.search);
  const { token } = await post('', 'open', { key }, VIEW_MS);
  if (typeof token !== 'string' || !token) throw new Error('Bullpen gave an answer this page does not know.');
  sessionStorage.setItem(KEPT, token);
  return token;
}

const drafts = new Map();
const sending = new Map();
let open = null;

export function openAnswer(worker, { token }) {
  if (!worker?.id || !token) throw new Error('openAnswer needs a worker with an id and the page token');
  closeAnswer();
  const panel = buildPanel(worker);
  panel.token = token;
  open = panel;
  document.body.append(panel.host);
  panel.dialog.showModal();
  panel.name.focus();
  if (sending.has(worker.id)) follow(panel, sending.get(worker.id));
  else look(panel);
}

export function closeAnswer() {
  if (!open) return;
  const { host, dialog, opener } = open;
  open = null;
  dialog.close();
  host.remove();
  if (opener?.isConnected) opener.focus();
}

function buildPanel(worker) {
  const host = document.createElement('div');
  const root = host.attachShadow({ mode: 'open' });
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(CSS);
  root.adoptedStyleSheets = [sheet];
  const name = el('h2', { id: 'name', tabIndex: -1, textContent: visible(worker.name || 'Terminal') });
  const main = el('main');
  const dialog = el('dialog', {}, el('header', {}, name, closeButton()), main);
  dialog.setAttribute('aria-labelledby', 'name');
  dialog.addEventListener('cancel', e => { e.preventDefault(); closeAnswer(); });
  // The office page has its own shortcuts, which must not react to typing in here.
  for (const type of ['keydown', 'keyup', 'keypress']) host.addEventListener(type, e => e.stopPropagation());
  root.append(dialog);
  return { worker, host, dialog, name, main, opener: document.activeElement };
}

function closeButton() {
  const button = el('button', { type: 'button', className: 'key shut', onclick: closeAnswer });
  button.setAttribute('aria-label', 'Close');
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 7 7');
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  path.setAttribute('d', 'M0 0h2v1h1v1h1V1h1V0h2v2H6v1H5v1h1v1h1v2H5V6H4V5H3v1H2v1H0V5h1V4h1V3H1V2H0z');
  svg.append(path);
  button.append(svg);
  return button;
}

async function look(panel) {
  show(panel, note('', 'Reading the terminal'));
  let answer;
  try {
    answer = await post(panel.token, 'view', { worker: panel.worker.id }, VIEW_MS);
    if (answer.result === 'ok') checkPrompt(answer.prompt);
  } catch (e) {
    return outcome(panel, 'bad', 'The terminal could not be read', e.message);
  }
  if (answer.result === 'ok') showPrompt(panel, answer.prompt);
  else outcome(panel, 'bad', answer.message || 'The terminal could not be read', '');
}

function showPrompt(panel, prompt, warning) {
  const parts = [];
  if (warning) parts.push(warning);
  parts.push(el('h3', { tabIndex: -1, textContent: visible(prompt.title) }));
  if (prompt.body) parts.push(screen(prompt));

  if (prompt.kind === 'unknown') {
    parts.push(el('p', { className: 'soft', textContent: 'Bullpen cannot answer this from here. Use the terminal itself.' }));
  } else if (prompt.options.length) {
    parts.push(...optionGroups(panel, prompt));
  }
  if (prompt.takes_text) parts.push(messageForm(panel, prompt));
  else if (prompt.kind === 'busy') parts.push(el('p', { className: 'soft', textContent: 'There is nothing to answer right now.' }));
  else if (prompt.kind === 'composer') parts.push(el('p', { className: 'soft', textContent: 'Bullpen cannot send a message to this session. Type it in the terminal itself.' }));
  if (!prompt.options.length) parts.push(lookButton(panel, 'Look again'));

  panel.settled = performance.now() + SETTLE_MS;
  show(panel, ...parts);
  const tail = panel.main.querySelector('.tail');
  if (tail) tail.scrollTop = tail.scrollHeight;
}

function screen(prompt) {
  // A permission or question is shown in full, so that nothing is approved unseen inside a scroll box.
  const box = el('div', { className: prompt.options.length ? 'screen' : 'screen tail', tabIndex: prompt.options.length ? -1 : 0 });
  box.setAttribute('role', 'group');
  box.setAttribute('aria-label', 'Terminal text');
  for (const line of prompt.body.split('\n')) {
    box.append(el('div', { className: /^[\s─━═╌▔▁]{20,}$/.test(line) ? 'rule' : '', textContent: visible(line) }));
  }
  return box;
}

function optionGroups(panel, prompt) {
  const isLasting = o => prompt.kind === 'permission' && !ONE_TIME.test(o.label) && !REFUSAL.test(o.label);
  const button = o => {
    const b = el('button', { type: 'button', className: 'key' });
    // A row break in a label is one the terminal made. It may be inside a word, so it is not turned into a space.
    const label = el('span', {}, ...o.label.split('\n').map(row => el('span', { className: 'row', textContent: visible(row) })));
    if (o.detail) label.append(el('small', { textContent: visible(o.detail) }));
    b.append(label);
    if (typeof o.checked === 'boolean') {
      b.setAttribute('role', 'checkbox');
      b.setAttribute('aria-checked', String(o.checked));
    }
    b.addEventListener('click', e => {
      if (e.detail > 1 || performance.now() < panel.settled) return;
      send(panel, prompt, { option: o.id }, o.label);
    });
    return b;
  };
  const lasting = prompt.options.filter(isLasting);
  const groups = [el('div', { className: 'options' }, ...prompt.options.filter(o => !isLasting(o)).map(button))];
  if (lasting.length) {
    groups.push(el('div', { className: 'lasting' },
      el('p', { textContent: 'These allow more than this one time' }),
      el('div', { className: 'options' }, ...lasting.map(button))));
  }
  return groups.filter(g => g.childElementCount);
}

function messageForm(panel, prompt) {
  const id = panel.worker.id;
  const box = el('textarea', { id: 'message', value: drafts.get(id) || '', spellcheck: true });
  const words = {
    composer: 'Message',
    busy: 'Message, read when the current turn ends',
    question: 'Or answer in your own words',
    permission: 'Or say what to change',
  };
  const label = el('label', { htmlFor: 'message', textContent: words[prompt.kind] });
  const problem = el('p', { hidden: true });
  problem.setAttribute('role', 'alert');
  const submit = () => {
    if (performance.now() < panel.settled) return;
    const length = box.value.trim().length;
    if (!length || length > MAX_TEXT) {
      problem.textContent = length ? `This is ${length} characters long. The limit is ${MAX_TEXT}.` : 'Write a message first.';
      problem.hidden = false;
      box.focus();
      return;
    }
    send(panel, prompt, { text: box.value }, 'your message');
  };
  box.addEventListener('input', () => {
    problem.hidden = true;
    drafts.set(id, box.value);
  });
  box.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || !e.ctrlKey || e.repeat || e.isComposing) return;
    e.preventDefault();
    submit();
  });
  const button = el('button', { type: 'button', className: 'key', textContent: 'Send message' });
  button.addEventListener('click', e => { if (e.detail <= 1) submit(); });
  return el('div', {}, label, box, problem,
    el('div', { className: 'send' }, button, el('span', { className: 'soft hint', textContent: 'or press Ctrl+Enter' })));
}

function send(panel, prompt, answer, label) {
  const id = panel.worker.id;
  if (open !== panel || sending.has(id)) return;
  const body = { worker: id, fingerprint: prompt.fingerprint, ...answer };
  const reply = post(panel.token, 'reply', body, REPLY_MS).then(
    result => ({ result, prompt }),
    error => ({ error, prompt }),
  );
  const job = { label, reply };
  sending.set(id, job);
  reply.then(({ result }) => {
    sending.delete(id);
    if (!['sent', 'queued'].includes(result?.result)) return;
    dispatchEvent(new CustomEvent('bullpen-arrived', { detail: { ids: [id] } }));
    if (answer.text !== undefined) drafts.delete(id);
  });
  follow(panel, job);
}

async function follow(panel, { label, reply }) {
  show(panel, note('', 'Sending', visible(label.replaceAll('\n', ' ')), 'Waiting until the terminal shows that it arrived.'));
  const { result, error, prompt } = await reply;
  if (error) {
    if (error.nothingSent) return outcome(panel, 'bad', 'Nothing was sent', error.message);
    return outcome(panel, 'warn', 'Could not confirm that it arrived', `${error.message} Look at the terminal before you answer again.`);
  }
  const text = result.message;
  switch (result.result) {
    case 'sent':
      if (stillTicking(prompt, result.prompt)) return showPrompt(panel, result.prompt);
      return outcome(panel, 'good', 'Confirmed', 'The terminal took your answer.');
    case 'queued':
      return outcome(panel, 'good', 'Queued', text);
    case 'changed':
      return outcome(panel, 'warn', 'This changed since you looked', text);
    case 'busy':
    case 'unavailable':
      return outcome(panel, 'bad', 'Nothing was sent', text);
    case 'refused':
      if (isPrompt(result.prompt)) return showPrompt(panel, result.prompt, note('bad', 'Nothing was sent', text));
      return outcome(panel, 'bad', 'Nothing was sent', text);
    case 'unconfirmed':
      return outcome(panel, 'warn', 'Could not confirm that it arrived', `${text} Look at the terminal before you answer again.`);
    default:
      return outcome(panel, 'warn', 'Could not confirm that it arrived', 'Bullpen gave an answer this page does not know. Check the terminal itself.');
  }
}

function stillTicking(before, after) {
  return before.multi && isPrompt(after) && after.multi && after.title === before.title && after.body === before.body;
}

function outcome(panel, tone, title, text) {
  const kept = drafts.get(panel.worker.id)?.trim() ? 'Your unsent message is kept.' : '';
  show(panel, note(tone, title, text, tone === 'good' ? '' : kept), lookButton(panel, 'See what it says now'));
}

function lookButton(panel, textContent) {
  return el('button', { type: 'button', className: 'key', textContent, onclick: () => look(panel) });
}

function note(tone, title, ...texts) {
  const heading = el('h3', { tabIndex: -1, textContent: title });
  return el('div', { className: `note ${tone}` }, heading, ...texts.filter(Boolean).map(textContent => el('p', { textContent })));
}

function show(panel, ...parts) {
  if (open !== panel) return;
  panel.main.replaceChildren(...parts);
  panel.main.scrollTop = 0;
  // The heading takes focus after every step, so a held or repeated Enter can never reach a button.
  panel.main.querySelector('h3').focus({ preventScroll: true });
}

async function post(token, route, body, ms) {
  let response, answer;
  try {
    response = await fetch(`/api/answer/${route}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Bullpen': '1', 'X-Bullpen-Token': token },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(ms),
    });
    answer = await response.json();
  } catch (e) {
    throw new Error(e.name === 'TimeoutError' ? 'Bullpen did not answer in time.' : 'Bullpen could not be reached.');
  }
  if (response.ok && typeof answer?.result === 'string') return answer;
  const error = new Error(answer?.message || `Bullpen answered with error ${response.status}.`);
  error.nothingSent = answer?.result === 'rejected';
  throw error;
}

function isPrompt(p) {
  return Boolean(p) && KINDS.includes(p.kind) && typeof p.title === 'string' && typeof p.body === 'string'
    && typeof p.fingerprint === 'string' && Array.isArray(p.options);
}

function checkPrompt(p) {
  if (!isPrompt(p)) throw new Error('Bullpen gave an answer this page does not know.');
}

// Invisible and direction-changing characters could make a command read differently from what it is.
function visible(text) {
  return text.replace(/(?!\t)[\p{Cc}\p{Cf}]/gu, '\u{fffd}');
}

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}
