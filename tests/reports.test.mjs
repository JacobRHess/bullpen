import assert from 'node:assert/strict';
import { test } from 'node:test';
import { drawKey, headline, lineWords, reportNodes } from '../src/bullpen/static/reports.js';

const NOW = 1.8e12, MIN = 60e3;
const agent = (id, more = {}) => ({ id, name: id, kind: 'claude', project: null, state: 'idle', since: NOW - 5 * MIN, activity: null, still: false, stale: null, helpers: 0, why: null, stopped: null, unreadable: false, line: null, to_write: false, ...more });
const facts = (more = {}) => ({ at: NOW, agents: [], projects: [], away: { since: NOW - 60 * MIN, upto: 4, agents: [], gaps: [], problem: null }, helpers: [], usage: [], unread: [], summary: { busy: false, error: null, missing: 0 }, ...more });

// Just enough of a page to read back what was put on it.
class Node {
  constructor(tag) { this.tag = tag; this.kids = []; this.on = {}; this.style = {}; }
  append(...kids) { this.kids.push(...kids); }
  addEventListener(what, act) { this.on[what] = act; }
  get firstChild() { return this.kids[0]; }
  get textContent() { return this.kids.map((k) => k.textContent ?? String(k)).join(this.tag === 'p' || this.tag === 'button' ? ' ' : '\n'); }
  all(tag) { return this.kids.filter((k) => k instanceof Node).flatMap((k) => [...(k.tag === tag ? [k] : []), ...k.all(tag)]); }
}
globalThis.document = { createElement: (tag) => new Node(tag) };
const show = (more, on) => reportNodes(facts(more), on)[0];

test('the headline counts what code knows and nothing else', () => {
  const some = [agent('a', { state: 'waiting', why: 'waiting' }), agent('b', { why: 'question' }), agent('c', { state: 'working' }), agent('d'), agent('e', { state: 'working', stale: NOW - MIN })];
  assert.equal(headline(some), '2 need you, 1 working, 1 idle, 1 not seen just now.');
  assert.equal(headline([agent('a', { why: 'stopped' })]), '1 needs you.');
  assert.equal(headline([]), 'Nobody is in the office.');
});

test('a line is short sentences, and leaves out what the model did not say', () => {
  assert.equal(lineWords({ did: 'Fixed the login', doing: 'Runs the tests.', needs: 'A test account' }), 'Fixed the login. Now: Runs the tests. Needs: A test account.');
  assert.equal(lineWords({ did: null, doing: null, needs: null }), '');
});

test('those who need the user are shown first, whatever the model wrote', () => {
  const calm = { did: 'Nothing is needed here', doing: null, needs: null, at: NOW, old: false };
  const text = show({ agents: [agent('Harbor', { state: 'waiting', why: 'waiting', activity: 'Permission prompt', line: calm }), agent('Pier')] }).textContent;
  assert.match(text, /Harbor Waiting for you 5m[\s\S]*Needs your answer: Permission prompt[\s\S]*Nothing is needed here\.[\s\S]*Since you last looked[\s\S]*Everyone else \(1\)[\s\S]*Pier Idle 5m/);
});

test('an old line says how old it is', () => {
  const line = { did: 'Read the notes.', doing: null, needs: null, at: NOW - 12 * MIN, old: true };
  assert.match(show({ agents: [agent('Pier', { line })] }).textContent, /12m ago: Read the notes\./);
});

test('a failed call is said, the facts stay, and it can be tried again', () => {
  const pressed = [], on = { onWrite: () => pressed.push('write') };
  const node = show({ agents: [agent('Pier', { state: 'working', activity: 'Running tests', to_write: true })], summary: { busy: false, error: 'Claude is over its usage limit', missing: 1 } }, on);
  assert.match(node.textContent, /The summary is missing for 1 agent\. Claude is over its usage limit\. What you see here is what Bullpen knows without it\./);
  assert.match(node.textContent, /Running tests/);
  node.all('button').find((b) => b.textContent === 'Try again').on.click();
  assert.deepEqual(pressed, ['write']);
});

test('nothing can be pressed that the panel did not offer, and writing is not offered when nothing is missing', () => {
  assert.equal(show({ agents: [agent('Pier', { why: 'question' })], summary: { busy: false, error: null, missing: 1 } }).all('button').length, 0);
  assert.equal(show({ agents: [agent('Pier')] }, { onWrite() {} }).all('button').length, 0);
});

test('news name what happened, what is so now, and when nobody was looking', () => {
  const pressed = [], events = [1, 2, 3, 4, 5].map((n) => ({ kind: n === 1 ? 'asked' : 'finished', at: NOW - n * MIN, note: n === 1 ? 'Permission prompt' : null }));
  const away = { since: NOW - 60 * MIN, upto: 7, problem: null, gaps: [[NOW - 50 * MIN, NOW - 20 * MIN]], agents: [{ id: 'a', name: 'Harbor', state: 'working', events }, { id: 'b', name: 'Pier', state: null, events: [{ kind: 'left', at: NOW, note: null }] }] };
  const node = show({ away }, { onSeen: (upto) => pressed.push(upto), onPick: (id) => pressed.push(id) });
  assert.match(node.textContent, /Harbor Working now[\s\S]*asked you something\. Permission prompt\.[\s\S]*And 2 more before that\.[\s\S]*Pier Not here now[\s\S]*was gone when Bullpen looked[\s\S]*Bullpen was not looking from/);
  node.all('button').find((b) => b.textContent === "I've seen this").on.click();
  node.all('button').find((b) => /Harbor/.test(b.textContent)).on.click();
  assert.deepEqual(pressed, [7, 'a']);
  assert.ok(!node.all('button').some((b) => /Pier/.test(b.textContent)), 'someone who left cannot be picked');
});

test('usage shows what is left, and what is not known stays unknown', () => {
  const text = show({ usage: [{ name: 'Claude, week', percent: 72, left: 28 }, { name: 'OpenCode spent', amount: '$1.20' }, { name: 'Codex', problem: 'x' }] }).textContent;
  assert.match(text, /Claude, week 28% left[\s\S]*OpenCode spent \$1\.20[\s\S]*Codex not readable/);
  assert.match(show({ usage: null }).textContent, /Reading usage/);
});

test('a finding whose line is not there says so', () => {
  const found = { title: 'Off by one', file: 'till.py', line: 9, detail: 'The last row is skipped.', exists: false };
  const text = show({ helpers: [{ name: 'Looking for a bug', place: 'shop', state: 'done', say: 'One.', error: null, new: true, findings: [found] }] }).textContent;
  assert.match(text, /What the chudlings found \(1, 1 new\)[\s\S]*till\.py, line 9\. Bullpen could not find that line/);
});

test('the key changes with the facts, not with every second', () => {
  const at = Math.ceil(NOW / MIN) * MIN;
  assert.equal(drawKey(facts({ at })), drawKey(facts({ at: at + 20e3 })));
  assert.notEqual(drawKey(facts({ at })), drawKey(facts({ at: at + MIN })));
  assert.notEqual(drawKey(facts({ at })), drawKey(facts({ at, unread: ['Codex'] })));
});
