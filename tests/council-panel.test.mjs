// The window of the council, on just enough of a page to press its buttons.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

class Node {
  constructor(tag = '', text = '') { Object.assign(this, { tag, own: text, childNodes: [], parentNode: null, listeners: {}, dataset: {}, className: '', value: '', hidden: false, scrollLeft: 0, open: false }); }
  get textContent() { return this.tag ? this.childNodes.map((n) => n.textContent).join('') : this.own; }
  set textContent(text) { this.replaceChildren(String(text)); }
  get firstChild() { return this.childNodes[0] ?? null; }
  get firstElementChild() { return this.childNodes.find((n) => n.tag) ?? null; }
  get nextSibling() { const all = this.parentNode.childNodes; return all[all.indexOf(this) + 1] ?? null; }
  get all() { return this.childNodes.flatMap((n) => [n, ...n.all]); }
  get style() { return { setProperty() {} }; }
  get classList() {
    const has = () => new Set(this.className.split(' ').filter(Boolean)), keep = (s) => { this.className = [...s].join(' '); };
    return { contains: (c) => has().has(c), toggle: (c, on) => { const s = has(); if (on) s.add(c); else s.delete(c); keep(s); } };
  }
  insertBefore(n, at) { n.remove(); this.childNodes.splice(at ? this.childNodes.indexOf(at) : this.childNodes.length, 0, n); n.parentNode = this; return n; }
  append(...nodes) { for (const n of nodes) this.insertBefore(n instanceof Node ? n : new Node('', String(n)), null); }
  appendChild(n) { return this.insertBefore(n, null); }
  replaceChildren(...nodes) { for (const n of [...this.childNodes]) n.remove(); this.append(...nodes); }
  remove() { if (this.parentNode) this.parentNode.childNodes = this.parentNode.childNodes.filter((n) => n !== this); this.parentNode = null; }
  querySelectorAll(tag) { return this.all.filter((n) => n.tag === tag); }
  setAttribute() {}
  focus() {}
  addEventListener(type, act) { (this.listeners[type] ??= []).push(act); }
  fire(type, target = this) { for (const act of this.listeners[type] ?? []) act({ target, key: '', stopPropagation() {}, preventDefault() {} }); }
  showModal() { this.open = true; }
  close() { this.open = false; this.fire('close'); }
  getContext() { return new Proxy({}, { get: (t, k) => t[k] ?? (() => undefined), set: () => true }); }
}
// As in a browser, a list cannot hold a value that none of its options has.
class Select extends Node {
  get options() { return this.childNodes; }
  get value() { return this.held ?? ''; }
  set value(v) { this.held = this.childNodes?.some((o) => o.value === v) ? v : ''; }
  replaceChildren(...nodes) { super.replaceChildren(...nodes); this.value = this.held; }
}
const header = new Node('button');
globalThis.document = { createElement: (tag) => (tag === 'select' ? new Select(tag) : new Node(tag)), getElementById: () => header, body: new Node('body') };
globalThis.Option = function Option(text, value) { return Object.assign(new Node('option'), { textContent: text, value }); };
const { Council } = await import('../src/bullpen/static/council.js');
const { ONLY_TO_LOOK, allow } = await import('../src/bullpen/static/post.js');
allow('token');

const who = (id, kind, more = {}) => ({ id, kind, name: id, uses: 'a plan', default: true, with_project: kind !== 'opencode', asks_for_files: kind === 'opencode', up_to_usd: null, ...more });
const EVERYONE = [who('sonnet', 'claude'), who('opus', 'claude', { default: false, with_project: false }), who('codex', 'codex'), who('free', 'opencode')];
const seat = (id, letter, more = {}) => ({ id, kind: 'claude', name: id, letter, state: 'asked', doing: null, answer: null, partial: null, error: null, verdict: null, ...more });
const sitting = (more = {}) => ({ id: 'n', question: 'Which shed?', project: null, state: 'running', stopping: false, stage: 'answers', started: Date.now(), ended: null, cost_usd: null, saved: false, final: null, notes: [], chair: { name: 'Chair', state: null, error: null }, ranking: null, members: [seat('sonnet', 'A', { answer: 'Blue' }), seat('codex', 'B'), seat('opus', 'C')], ...more });

/** An open window. `says` is what the server answers next, and `posts` what it was asked to do. */
async function openWindow(t, said = {}) {
  const says = { now: null, looking: false, members: EVERYONE, missing: [], chair: null, limits: { least: 2, most: 6, most_local: 2, question: 4000, minutes: 13 }, projects: ['shed', 'barn'], saved: [], ...said };
  const posts = [], server = { says, posts, raw: null, refuse: null };
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    if (!options.method) return new Response(server.raw ?? JSON.stringify(says));
    posts.push([path.split('/').at(-1), JSON.parse(options.body)]);
    return server.refuse ? new Response(server.refuse, { status: 409 }) : new Response('{"id":"n"}');
  });
  const council = new Council({ changed() {}, calm: () => true }), { panel } = council;
  t.after(() => { panel.box.close(); council.poll = async () => {}; clearTimeout(council.timer); });
  await council.poll();
  panel.open();
  await council.poll();
  const ticks = () => panel.members.querySelectorAll('input');
  return {
    council, panel, server, posts, says,
    ticked: () => ticks().filter((x) => x.checked).map((x) => x.value),
    tick: (id, on = true) => { const x = ticks().find((n) => n.value === id); x.checked = on; x.fire('change'); },
    choose: (name) => { panel.project.value = name; panel.project.fire('change'); },
    ask: (text) => { panel.question.value = text; panel.question.fire('input'); },
  };
}

test('a page that can only look says so instead of asking a council', async (t) => {
  allow(null);
  t.after(() => allow('token'));
  const w = await openWindow(t);
  w.ask('Which shed?');
  assert.equal(w.panel.why.textContent, ONLY_TO_LOOK);
  assert.ok(w.panel.go.disabled);
  await w.panel.start();
  assert.deepEqual(w.posts, []);
});

test('a project never brings in a cloud model or one more Claude', async (t) => {
  const w = await openWindow(t, { members: EVERYONE.filter((m) => m.kind !== 'codex') });
  assert.deepEqual(w.ticked(), ['sonnet', 'free']);
  w.ask('Which shed?');
  w.choose('shed');
  assert.deepEqual(w.ticked(), ['sonnet']);
  assert.match(w.panel.why.textContent, /at least 2/);
  assert.match(w.panel.shared.textContent, /cloud models are not ticked/);
});

test('a cloud model that was only ticked by default gets off when a project is picked', async (t) => {
  const w = await openWindow(t);
  w.tick('opus');
  assert.deepEqual(w.ticked(), ['sonnet', 'opus', 'codex', 'free']);
  w.choose('shed');
  assert.deepEqual(w.ticked(), ['sonnet', 'opus', 'codex']);
});

test('a cloud model gets project files only after the user allowed exactly that', async (t) => {
  const w = await openWindow(t), { panel } = w;
  w.ask('Which shed?');
  w.choose('shed');
  assert.equal(panel.consent.hidden, true);
  w.tick('free');
  assert.equal(panel.consent.hidden, false);
  assert.match(panel.allowing.textContent, /shed to free/);
  assert.equal(panel.go.disabled, true);
  await panel.start();
  assert.deepEqual(w.posts, []);
  panel.allow.checked = true;
  panel.allow.fire('change');
  assert.equal(panel.go.disabled, false);
  w.choose('barn');
  w.tick('free');
  assert.equal(panel.go.disabled, true, 'what was allowed for one project does not hold for another');
  panel.allow.checked = true;
  panel.allow.fire('change');
  await panel.start();
  assert.deepEqual(w.posts, [['start', { question: 'Which shed?', members: ['sonnet', 'codex', 'free'], project: 'barn', cloud_files: true }]]);
});

test('without a cloud model or without a project nothing is said about cloud files', async (t) => {
  const w = await openWindow(t);
  w.ask('Which shed?');
  await w.panel.start();
  assert.deepEqual(w.posts, [['start', { question: 'Which shed?', members: ['sonnet', 'codex', 'free'], project: null }]]);
});

test('a chosen project that has gone holds the council back', async (t) => {
  const w = await openWindow(t);
  w.ask('About shed');
  w.choose('shed');
  assert.equal(w.panel.go.disabled, false);
  w.says.projects = [];
  await w.council.poll();
  assert.equal(w.panel.project.value, 'shed');
  assert.equal(w.panel.about.hidden, false);
  assert.match(w.panel.why.textContent, /shed is not on the blackboard/);
  await w.panel.start();
  assert.deepEqual(w.posts, []);
  w.choose('');
  assert.equal(w.panel.go.disabled, false);
  assert.equal(w.panel.about.hidden, true);
});

test('the ticks survive while the server looks for members again', async (t) => {
  const w = await openWindow(t);
  w.tick('codex', false);
  w.tick('opus');
  Object.assign(w.says, { looking: true, members: [] });
  await w.council.poll();
  assert.deepEqual(w.ticked(), []);
  Object.assign(w.says, { looking: false, members: EVERYONE });
  await w.council.poll();
  assert.deepEqual(w.ticked(), ['sonnet', 'opus', 'free']);
});

test('a council that the server lost stays on the page and says so', async (t) => {
  const w = await openWindow(t, { now: sitting() });
  assert.match(w.panel.state.textContent, /1 of 3/);
  Object.assign(w.says, { now: null, looking: true, members: [] });
  await w.council.poll();
  assert.ok(w.panel.page.childNodes.includes(w.panel.case));
  assert.equal(w.panel.asked.textContent, 'Which shed?');
  assert.match(w.panel.answers.textContent, /Blue/);
  assert.match(w.panel.notes.textContent, /restarted/);
  assert.equal(w.panel.state.textContent, 'The council broke off');
  assert.equal(w.council.running, undefined);
  assert.equal(w.panel.stop.hidden, true);
  w.panel.again.fire('click');
  assert.equal(w.panel.question.value, 'Which shed?');
});

test('the winner is in view when the answers change places', async (t) => {
  const w = await openWindow(t, { now: sitting() });
  w.panel.answers.scrollLeft = 650;
  await w.council.poll();
  assert.equal(w.panel.answers.scrollLeft, 650, 'nothing moves while they answer');
  w.says.now = sitting({ state: 'done', stage: null, ended: Date.now(), ranking: [{ id: 'opus', place: 1 }, { id: 'sonnet', place: 2 }, { id: 'codex', place: 3 }], final: { answer: 'Blue', agreed: [], disagreed: [] } });
  await w.council.poll();
  assert.match(w.panel.answers.childNodes[0].textContent, /opus/);
  assert.equal(w.panel.answers.scrollLeft, 0);
});

test('a stop is shown from the press until the last member has ended', async (t) => {
  const w = await openWindow(t, { now: sitting() }), { panel } = w;
  const pressed = panel.halt();
  assert.match(panel.state.textContent, /Stopping/);
  assert.equal(panel.stop.disabled, true);
  await pressed;
  await w.council.poll();
  assert.match(panel.state.textContent, /Stopping/);
  assert.equal(panel.stop.disabled, true);
  await panel.halt();
  assert.deepEqual(w.posts, [['stop', { id: 'n' }]]);
  w.says.now = sitting({ state: 'stopped', stage: null, ended: Date.now() });
  await w.council.poll();
  assert.equal(panel.state.textContent, 'You stopped the council');
});

test('a stop that was refused can be pressed again', async (t) => {
  const w = await openWindow(t, { now: sitting() });
  w.server.refuse = 'Not now.';
  await w.panel.halt();
  assert.equal(w.panel.stop.disabled, false);
  assert.equal(w.panel.trouble.textContent, 'Not now.');
});

test('only a press that begins and ends outside closes the window', async (t) => {
  const { panel } = await openWindow(t), { box, question } = panel;
  const press = (from, to) => { box.fire('pointerdown', from); box.fire('pointerup', to); box.fire('click', from === to ? to : box); };
  press(question, box);
  assert.equal(box.open, true, 'selecting text that ends outside');
  press(box, question);
  assert.equal(box.open, true);
  press(box, box);
  assert.equal(box.open, false);
});

test('an answer that the page cannot read is not called lost contact', async (t) => {
  const w = await openWindow(t);
  const judged = seat('sonnet', 'A', { verdict: { state: 'judged', notes: [] } });
  for (const now of [sitting({ members: [null] }), sitting({ members: undefined }), sitting({ members: [judged] }), sitting({ notes: null }), 'x']) {
    w.says.now = now;
    await w.council.poll();
    assert.match(w.panel.trouble.textContent, /councils this page cannot read/);
  }
  Object.assign(w.says, { now: null, members: [null] });
  await w.council.poll();
  assert.match(w.panel.trouble.textContent, /list of members this page cannot read/);
  w.server.raw = '<h1>Hello</h1>';
  await w.council.poll();
  assert.match(w.panel.trouble.textContent, /sent something that is not a council/);
  t.mock.method(globalThis, 'fetch', async () => { throw new TypeError('no'); });
  await w.council.poll();
  assert.match(w.panel.trouble.textContent, /Lost contact/);
});

test('a phone held sideways gets the small heading without the picture', () => {
  const css = readFileSync(new URL('../src/bullpen/static/council.css', import.meta.url), 'utf8');
  assert.match(css, /@media \(max-height: 500px\) \{ #council-panel \.scene \{ display: none; \} \}/);
  assert.match(css, /@media \(max-width: 800px\), \(max-height: 500px\) \{\s+#council-panel \{ width: 100vw; height: 100dvh;/);
});
