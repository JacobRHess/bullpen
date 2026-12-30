import assert from 'node:assert/strict';
import { test } from 'node:test';
import { findsFor, lengthOf, mailOf, standing, together, wrap } from '../src/bullpen/static/talk-words.js';

const m = (result, message = '', more = {}) => ({ result, message, lead: null, ...more });
const letters = (t) => [...t].length;

test('only what the server saw arrive is called arrived', () => {
  assert.deepEqual(standing(m('sent')), ['Arrived', false]);
  assert.deepEqual(standing(m('sent', '', { lead: 'Ann' })), ['Arrived at its lead, Ann', false]);
  for (const result of ['sending', 'waiting', 'queued', 'unconfirmed', 'skipped']) assert.doesNotMatch(standing(m(result, 'Why.'))[0], /^Arrived/);
});

test('a message that did not go says why, and a cancelled one is no fault', () => {
  assert.deepEqual(standing(m('skipped', 'It left.')), ['Not sent. It left.', true]);
  assert.deepEqual(standing(m('skipped', 'You stopped this message before it was sent.')), ['Cancelled. Nothing was sent.', false]);
  assert.ok(standing(m('unconfirmed', 'Look there.'))[1]);
});

test('an unknown result is an error, not a guess', () => {
  assert.throws(() => standing(m('delivered')), /delivered/);
});

test('a bubble holds a few whole lines and says when more follows', () => {
  assert.deepEqual(wrap('one two three', 7, 3, letters), ['one two', 'three']);
  assert.deepEqual(wrap('one two three four five six', 7, 2, letters), ['one two', 'three…']);
  const long = wrap('x'.repeat(50), 10, 3, letters);
  assert.deepEqual(long, [`${'x'.repeat(9)}…`]);
  assert.ok(wrap('aaaa bbbb cccc dddd', 5, 2, letters).every((l) => letters(l) <= 5));
});

test('a bubble shows no marks and no characters that turn the text around', () => {
  assert.deepEqual(wrap('**Done**\n`a.js`\u202Eevil', 40, 3, letters), ['Done a.js evil']);
});

test('a message for a subagent waits for its lead, and says so', () => {
  assert.deepEqual(standing(m('waiting', 'It is working.', { lead: 'Ann' })), ['Waits for its lead, Ann. It is working.', false]);
  assert.deepEqual(standing(m('waiting', 'It is working.')), ['It is working.', false]);
});

test('the list tells an answer, a failure and a cancelled message apart', () => {
  assert.deepEqual(mailOf(m('sent', '', { reply: 'Yes.' })), { words: 'New answer', answer: true });
  assert.equal(mailOf(m('sent', 'It was stopped.')).words, 'No answer');
  assert.equal(mailOf(m('skipped', 'It left.')).words, 'Not sent');
  assert.equal(mailOf(m('unconfirmed')).words, 'Not certain');
  assert.equal(mailOf(m('skipped', 'You stopped this message before it was sent.')), null);
});

test('a text is counted as the server counts it', () => {
  assert.equal(lengthOf(' a\tb\r\n\u{1F600} '), 8);
});

test('a message leaves the conversation only when the transcript has both sides of it', () => {
  const m = (id, at, text, more) => ({ id, at, text, about: null, result: 'sent', reply: null, replyDone: false, ...more });
  const told = { at: 1000, told: 'Go' }, said = { at: 2000, said: 'Done now.' }, later = { at: 9e6, told: 'Go' }, idle = { idle: true };
  const names = (items, all) => together(items, all).map(({ item, m: message, known }) => (item ? item.told ?? item.said ?? 'item' : `${message.id}${known ? '+' : ''}`));
  assert.deepEqual(names([told, said], [m('a', 900, 'Go', { reply: 'Done now.', replyDone: true })]), ['Go', 'Done now.']);
  assert.deepEqual(names([told], [m('a', 900, 'Go', { reply: 'Elsewhere.', replyDone: true })]), ['Go', 'a+'], 'an answer the transcript lacks stays');
  assert.deepEqual(names([told], [m('a', 900, 'Go', { result: 'unconfirmed', replyDone: true })]), ['a', 'Go'], 'a doubtful one keeps its warning');
  assert.deepEqual(names([told, said], [m('a', 900, 'Go', { result: 'skipped', replyDone: true })]), ['a', 'Go', 'Done now.']);
  assert.deepEqual(names([told], [m('a', 5e6, 'Go')]), ['Go', 'a'], 'the same words from long before are another message');
  assert.deepEqual(names([told, later], [m('a', 900, 'Go'), m('b', 8.95e6, 'Go')]), ['Go', 'Go']);
  assert.deepEqual(names([idle], []), ['item']);
  assert.deepEqual(names([idle], [m('a', 1, 'Go')]), ['a']);
});

test('a finding that somebody has settled is not offered as something to do, also when one job settled two', () => {
  const f = (title, more) => ({ title, file: 'a.py', line: 1, detail: '', exists: true, ...more });
  const work = { files: ['a.py'], count: 1 };
  const reports = [
    { id: 'r1', helped: 'lead', findings: [f('one'), f('two'), f('three')] },
    { id: 'r2', helped: 'lead', findings: [f('did it', { work, source: ['r1', 0], also: [['r1', 1]] })] },
  ];
  assert.deepEqual(findsFor(reports, 'lead').map((x) => x.title), ['did it', 'three']);
});
