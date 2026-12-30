import assert from 'node:assert/strict';
import { test } from 'node:test';
import { lookOf, statusText, lostWords } from '../src/bullpen/static/status.js';

const NOW = 1e12, MIN = 60e3;
const idle = (minutes) => ({ state: 'idle', since: NOW - minutes * MIN });

test('idle splits by age, and an unknown start stays plain idle', () => {
  assert.deepEqual([0, 9, 11, 1439, 1441].map((m) => lookOf(idle(m), NOW)), ['done', 'done', 'idle', 'idle', 'asleep']);
  assert.equal(lookOf({ state: 'idle', since: null }, NOW), 'idle');
});

test('a turn that is over while its subagents run does not look like typing', () => {
  assert.equal(lookOf({ state: 'working', still: true }, NOW), 'holding');
  assert.equal(lookOf({ state: 'working' }, NOW), 'working');
  assert.equal(statusText({ state: 'working', still: true, activity: 'Waiting for its subagents' }, NOW), 'Waiting for its subagents');
});

test('words follow the state, and a reported activity wins', () => {
  assert.equal(statusText(idle(125), NOW), 'Idle 2h');
  assert.equal(statusText(idle(4 * 1440), NOW), 'Asleep, idle 4d');
  assert.equal(statusText({ state: 'waiting' }, NOW), 'Needs you');
  assert.equal(statusText({ state: 'working', activity: 'Editing a.js' }, NOW), 'Editing a.js');
});

test('an unknown state is an error, not a guess', () => {
  assert.throws(() => statusText({ state: 'busy', activity: 'x' }, NOW), /Unknown worker state: busy/);
});

test('a tab whose address is gone after a restart does not promise to come back', () => {
  assert.match(lostWords(true), /use the page that it opens\. This one stays closed\./);
  assert.match(lostWords(false), /Start it again to reopen the office\./);
});
