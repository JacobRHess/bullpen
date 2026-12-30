import assert from 'node:assert/strict';
import { test } from 'node:test';
import { beforeWords, costWords, fileProblem, joinEntries, loadOf, more, stripWords, tableWords } from '../src/bullpen/static/locals-words.js';

const BEFORE = { loaded: false, gb: 34.4, there: [{ model: 'muse', gb: 16.7, busy: false }], goes: [], may: ['muse'], stuck: [], slow: false, full: false, free_gb: 64, chip: 12, speaker: '', busy: [], picture: false, gate: true, last: { seconds: 26, at: 1 } };

test('a load says its size, what is there, who may go and how long it took', () => {
  const words = beforeWords(BEFORE, 'fast', 'EVO').join(' ');
  for (const part of ['34.4 GB large', '64 GB free', '26 seconds last time', 'muse (16.7 GB)', 'may also take muse out']) assert.ok(words.includes(part), part);
  assert.ok(!words.includes('busy'));
  assert.match(beforeWords({ ...BEFORE, last: null }, 'fast', 'EVO').join(' '), /has not loaded it yet/);
});

test('a busy chip, a picture and a model at work are said', () => {
  const words = beforeWords({ ...BEFORE, there: [{ model: 'muse', gb: 16.7, busy: true }], stuck: ['muse'], chip: 98, picture: true }, 'fast', 'EVO').join(' ');
  for (const part of ['muse is at work, and this waits', 'The gate decides', '98% busy']) assert.ok(words.includes(part), part);
});

test('a press on load names exactly those who go', () => {
  assert.deepEqual(loadOf({ ...BEFORE, goes: ['muse'] }, 'fast'), { model: 'fast', goes: ['muse'] });
  assert.equal(loadOf({ ...BEFORE, loaded: true }, 'fast'), null);
});

test('the line over the office gives notice before the time is over, and says when it waits', () => {
  const t = { id: 'a', active: true, state: 'talking', left: 290, soon: true, needs: false, names: ['Nova', 'fast'], note: '' };
  assert.match(stripWords(t), /4 minutes left. Then it asks you/);
  assert.match(stripWords({ ...t, state: 'asks', left: 0 }), /waits for you/);
  assert.match(stripWords({ ...t, state: 'paused', needs: true, note: 'muse is in the way.' }), /waits for you. muse/);
  assert.equal(stripWords({ ...t, active: false, state: 'done' }), '');
  assert.equal(stripWords({ ...t, active: false, state: 'done' }, 'a'), 'The table talk is over');
  assert.equal(more(60), 'Another hour');
});

test('the table says who speaks, and who still does when it pauses', () => {
  const t = { state: 'talking', seats: [{ id: 'x', label: 'Nova' }], speaking: 'x', round: 2, rounds: 4, left: 600 };
  assert.equal(tableWords(t), 'Nova speaks. Round 2 of 4, 10 minutes left');
  assert.equal(tableWords({ ...t, state: 'paused' }), 'Pauses after Nova');
  assert.equal(costWords({ up_to_usd: 0 }), '');
  assert.match(costWords({ up_to_usd: 0.4, cost_usd: 0.02, untold: 1 }), /1 call did not tell its cost/);
});

test('entries that do not fit together are asked for again', () => {
  const e = (n) => ({ n });
  assert.deepEqual(joinEntries([e(0), e(1)], [e(2)], 3), [e(0), e(1), e(2)]);
  assert.deepEqual(joinEntries([e(0), e(1)], [], 2), [e(0), e(1)]);
  assert.deepEqual(joinEntries([], [e(2)], 3), []);
  assert.deepEqual(joinEntries([e(0), e(1), e(2)], [e(0), e(1), e(2), e(3)], 4).length, 4);
});

test('a file that is too large never leaves the page', () => {
  assert.match(fileProblem({ name: 'a.txt', size: 300_000 }, 0), /too large/);
  assert.match(fileProblem({ name: 'a.txt', size: 3 }, 3), /At most 3/);
  assert.equal(fileProblem({ name: 'a.txt', size: 3 }, 0), '');
});
