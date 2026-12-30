import assert from 'node:assert/strict';
import { test } from 'node:test';
import { neededHead, pressWords } from '../src/bullpen/static/needed.js';

const item = (more = {}) => ({ key: 'error|a', kind: 'error', id: 'a', name: 'Pier', words: 'Stopped with an error: Overloaded', since: 1, old: false, press: { act: 'fill', text: 'x' }, ...more });

test('the head says how much there is and what comes first', () => {
  assert.equal(neededHead([item(), item({ name: 'Till' })], []), '2 things to do. First: Pier');
  assert.equal(neededHead([item()], ['Codex']), '1 thing to do. First: Pier');
});

test('nothing to do takes no room, but an incomplete list says so', () => {
  assert.equal(neededHead([], []), '');
  assert.equal(neededHead([], ['Codex']), 'What to do is not complete');
  assert.equal(neededHead([item({ old: true })], []), 'Nothing new to do, 1 from before');
});

test('the key says what the press does', () => {
  assert.equal(pressWords(item()), 'Write to it');
  assert.equal(pressWords(item({ press: { act: 'pick' } })), 'Go to it');
  assert.equal(pressWords(item({ kind: 'handover', press: { act: 'finds' } })), 'See and give');
});
