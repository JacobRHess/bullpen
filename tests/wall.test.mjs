import assert from 'node:assert/strict';
import { test } from 'node:test';
import { ELSEWHERE, busyOnes, byProject, rank } from '../src/bullpen/static/wall.js';
import { together } from '../src/bullpen/static/talk-words.js';

const NOW = 1e12, MIN = 60e3;
const w = (id, state, more = {}) => ({ id, name: id, kind: 'claude', state, since: NOW - 60 * MIN, detail: {}, ...more });
const none = () => null;

test('who needs the user stands first, then who has news, and who was not seen comes last', () => {
  const news = (id) => (id === 'd' ? { words: 'New answer' } : null);
  const all = [w('a', 'idle'), w('b', 'working'), w('c', 'waiting', { stale: 5 }), w('d', 'idle'), w('e', 'waiting')];
  assert.deepEqual(byProject(all, [], NOW, news)[0].people.map((x) => x.id), ['e', 'd', 'b', 'a', 'c']);
  assert.ok(rank(all[4], NOW, null) < rank(all[3], NOW, news('d')));
});

test('the small wall leaves out who has long been idle', () => {
  const all = [w('a', 'idle'), w('b', 'working'), w('c', 'idle', { since: NOW - 2 * MIN }), w('d', 'open')];
  assert.deepEqual(busyOnes(all, NOW, none).map((x) => x.id), ['b', 'c']);
});

test('a team stands with its lead, and the project where somebody waits comes first', () => {
  const all = [w('lead', 'working'), w('sub', 'working', { parent: 'lead' }), w('asks', 'waiting'), w('alone', 'waiting'), w('there', 'working', { place: 'EVO' })];
  const topics = [{ name: 'shop', project: true, workers: ['lead'] }, { name: 'docs', project: true, workers: ['asks'] }, { name: 'a chat', project: false, workers: ['alone'] }];
  assert.deepEqual(byProject(all, topics, NOW, none).map((g) => [g.name, g.people.map((x) => x.id)]), [['docs', ['asks']], [ELSEWHERE, ['alone']], ['shop', ['lead', 'sub']], ['EVO', ['there']]]);
});

const m = (id, at, text, more) => ({ id, at, text, about: null, lead: null, result: 'sent', reply: null, replyDone: false, ...more });

test('a message shows how it stands until its answer comes, on the words in the conversation', () => {
  const told = { at: 1000, told: 'Go' }, live = { live: true };
  assert.equal(together([told], [m('a', 900, 'Go')])[0].state, 'Arrived. Waiting for its answer.');
  assert.match(together([told, live], [m('a', 900, 'Go')])[0].state, /at work on it/);
  assert.equal(together([told, { at: 2000, said: 'Done.' }], [m('a', 900, 'Go', { reply: 'Done.', replyDone: true })])[0].state, undefined);
});

test('of two equal requests the nearest in time is the one that was sent from here', () => {
  const rows = together([{ at: 1000, told: 'Go' }, { at: 60e3, told: 'Go' }], [m('a', 59e3, 'Go')]);
  assert.deepEqual(rows.map((r) => Boolean(r.state)), [false, true]);
});

test('words that a lead was given for its subagent are not told twice', () => {
  const told = { at: 1000, told: 'The user has a message for your subagent named "Ann". Please pass it on if you can: Look at the last card' };
  assert.equal(together([told], [m('a', 900, 'Look at the last card', { about: 'Ann' })]).length, 1);
  assert.equal(together([{ at: 1000, told: 'He said: Look at the last card' }], [m('a', 900, 'Look at the last card', { about: 'Ann' })]).length, 2);
});
