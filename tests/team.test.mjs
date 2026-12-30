import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { Arrivals, TOGETHER_MS, pennant } from '../src/bullpen/static/project-badge.js';
import { readable } from '../src/bullpen/static/manager.js';
import { linesFor, writeTeams } from '../src/bullpen/static/project-board.js';
import { byNeed, calling, canAdd, canJoin, canStartRest, foldersFor, planWords, sentence, stateOf, stateWords, tally, togetherWords, windows } from '../src/bullpen/static/team-words.js';

const part = (key, state, more = {}) => ({ key, role: key[0].toUpperCase() + key.slice(1), tool: 'claude', state, why: '', joins: false, worker: null, ...more });
const team = (parts, more = {}) => ({ id: 'a', name: 'harbor', goal: 'A page', mark: 0, mode: 'new', opening: false, joined: false, parts, ...more });
const many = (n) => Array.from({ length: n }, (_, i) => part(`p${i}`, 'working'));

test('whoever needs the user comes first, and an unknown state is an error', () => {
  const parts = [part('a', 'working'), part('b', 'done'), part('c', 'waiting'), part('d', 'at_door'), part('e', 'waiting')];
  assert.deepEqual(byNeed(parts).map((p) => p.key), ['c', 'e', 'd', 'a', 'b']);
  assert.deepEqual(calling(parts).map((p) => p.key), ['c', 'd', 'e']);
  assert.equal(tally(parts), '2 need you, 1 needs a look, 1 working, 1 says done');
  assert.throws(() => stateOf({ state: 'finished' }), /Unknown state of a team part: finished/);
});

test('nothing is worded as finished that only says so, and a failure names its reason', () => {
  assert.equal(stateWords(team([]), part('a', 'done')), 'Says it is done');
  assert.equal(stateWords(team([]), part('a', 'failed', { why: 'Windows said no.' })), 'Could not start: Windows said no.');
  assert.equal(stateWords(team([]), part('a', 'idle')), 'Stopped without saying it is done');
  assert.equal(stateWords(team([]), part('a', 'idle', { why: 'It waits for the others' })), 'It waits for the others');
  assert.equal(stateWords(team([], { opening: true }), part('a', 'not_started')), 'Waits for the first window');
  assert.equal(stateWords(team([]), part('a', 'not_started')), 'Not started');
});

test('the buttons only show when they can do something', () => {
  assert.ok(canJoin(team([part('a', 'done'), part('b', 'closed')])));
  assert.ok(!canJoin(team([part('a', 'done'), part('b', 'working')])));
  assert.ok(!canJoin(team([part('a', 'done'), part('b', 'done')], { joined: true })));
  assert.ok(canStartRest(team([part('a', 'working'), part('b', 'not_started')])));
  assert.ok(!canStartRest(team([part('a', 'at_door'), part('b', 'not_started')], { opening: true })));
  assert.deepEqual(windows([part('a', 'at_door'), part('b', 'failed'), part('c', 'closed'), part('d', 'idle')]).map((p) => p.key), ['a', 'd']);
});

test('the card names every plan that is used and who joins the parts', () => {
  assert.equal(planWords([part('a', 'working')]), 'Uses your Claude plan, and so do the helpers they start.');
  assert.match(planWords([part('a', 'working'), part('b', 'working', { tool: 'codex' })]), /^Uses your Claude and Codex plans/);
  assert.match(togetherWords(team([part('tests', 'working', { joins: true })])), /^Tests puts the parts together/);
  assert.match(togetherWords(team([part('a', 'working')], { mode: 'shared' })), /same folder/);
});

test('the form says an ordinary sentence with only what the user chose', () => {
  assert.equal(sentence({ wish: ' a snake game ' }), 'Start a team for this new project: a snake game');
  assert.equal(sentence({ wish: 'Fix the import.', folder: 'tidepool', size: '3', mix: true, beside: true }), 'Start another team for tidepool: Fix the import. Use a mix of tools. Hire 3 agents.');
  assert.equal(sentence({ wish: 'a game', mix: true }), 'Start a team for this new project: a game. Use a mix of tools.');
});

test('the number that was chosen comes after any number in the wish', () => {
  assert.equal(sentence({ wish: 'a planner for a team of 8 agents', size: '3' }), 'Start a team for this new project: a planner for a team of 8 agents. Hire 3 agents.');
});

test('closed parts leave room for new ones, and a shared folder has less room', () => {
  const five = [...many(3), part('a', 'closed'), part('b', 'stopped')];
  assert.equal(canAdd(team(five)), true);
  assert.equal(canAdd(team(many(5))), false);
  assert.equal(canAdd(team([...many(4), part('a', 'not_started')])), false);
  assert.equal(canAdd(team(many(3), { mode: 'shared' })), false);
});

test('while a team is opening, the first one waits for those whose window is still to come', () => {
  const door = new Arrivals(), outside = new Map([['w1', 'a']]);
  const p = team([part('x', 'working', { worker: 'w1' }), part('y', 'not_started'), part('z', 'not_started')], { opening: true });
  assert.deepEqual(door.admit([p], outside, 0), []);
  p.parts[1].worker = 'w2';
  p.parts[2].worker = 'w3';
  assert.deepEqual(door.admit([p], new Map([['w3', 'a'], ['w1', 'a'], ['w2', 'a']]), 4000), [['w1', 'w2', 'w3']]);
  p.parts[2].worker = null;
  assert.deepEqual(new Arrivals().admit([{ ...p, opening: false }], outside, 0), [['w1']]);
});

test('text on the canvas shows characters that would turn it round', () => {
  const written = [], canvas = readable({ fillText: (...a) => written.push(a), measureText: (s) => ({ width: s.length, of: s }) });
  canvas.fillText('Tests\u202edone', 3, 4);
  assert.deepEqual(written, [['Tests\ufffddone', 3, 4]]);
  assert.equal(canvas.measureText('a\u202eb').of, 'a\ufffdb');
  assert.match(readFileSync(new URL('../src/bullpen/static/office.js', import.meta.url), 'utf8'), /out = readable\(canvas\.getContext\('2d'\)\)/);
});

test('a folder is only offered under a plain name, and not when a team works there', () => {
  const topic = (name, project = true) => ({ name, project });
  assert.deepEqual(foldersFor([topic('tidepool'), topic('harbor'), topic('a session', false), topic('x: start a team'), topic('api')], [team([])]), ['api', 'tidepool']);
  assert.deepEqual(foldersFor(null, []), []);
});

test('a team waits at the door until everybody who was started is there', () => {
  const door = new Arrivals(), outside = new Map([['w1', 'a']]);
  const p = team([part('x', 'working', { worker: 'w1' }), part('y', 'running'), part('z', 'at_door')]);
  assert.deepEqual(door.admit([p], outside, 0), []);
  p.parts[1].worker = 'w2';
  assert.deepEqual(door.admit([p], new Map([['w2', 'a'], ['w1', 'a']]), 2000), [['w1', 'w2']]);
});

test('nobody waits longer than twelve seconds, or for a part that has no window yet', () => {
  const door = new Arrivals(), outside = new Map([['w1', 'a']]);
  const p = team([part('x', 'working', { worker: 'w1' }), part('y', 'running')]);
  assert.deepEqual(door.admit([p], outside, 500), []);
  assert.deepEqual(door.admit([p], outside, 500 + TOGETHER_MS - 1), []);
  assert.deepEqual(door.admit([p], outside, 500 + TOGETHER_MS), [['w1']]);
  for (const state of ['at_door', 'not_started', 'failed', 'closed', 'stopped']) {
    assert.deepEqual(new Arrivals().admit([team([p.parts[0], part('y', state)])], outside, 0), [['w1']]);
  }
  // The office may see an agent before the team knows which part it is.
  assert.deepEqual(new Arrivals().admit([team([part('x', 'at_door')])], outside, 0), [['w1']]);
});

test('the team never takes more lines than the blackboard has', () => {
  for (let n = 1; n <= 5; n++) for (let room = 1; room <= 6; room++) for (const others of [true, false]) {
    const p = linesFor(team(many(n)), room, others), used = p.goal + p.rows + p.tally;
    assert.ok(used >= 1 && used <= room, `${n} parts, ${room} lines`);
    assert.ok(!others || room < 2 || used < room);
    assert.ok(p.tally || p.rows * 2 >= n);
  }
});

test('the blackboard shows every part, and one that calls stays marked where its words do not fit', () => {
  const written = [], pen = (wide) => ({ size() {}, box() {}, measure: (s) => s.length * wide, text(s) { written.push(s); return s.length * wide; } });
  const p = team([part('page', 'working'), part('tests', 'waiting'), part('mails', 'done')]), at = { left: 0, right: 160, top: 11, line: 9, title: 11, scale: 1, room: 4, others: true };
  writeTeams(pen(3), [p], at);
  for (const words of ['harbor', '3 agents', 'Tests', 'needs you', 'Page', 'working', 'Mails', 'says done']) assert.ok(written.includes(words), words);
  written.length = 0;
  writeTeams(pen(6), [p], at);
  assert.ok(written.includes('Tests !') && !written.includes('needs you') && written.includes('Page'));
  written.length = 0;
  assert.ok(writeTeams(pen(3), [p, { ...p, name: 'plant-log', mark: 1 }], at) <= 4);
  assert.ok(written.includes('plant-log'));
});

test('the pennant has an outline all round and its own colour for each team', () => {
  const cells = pennant(0);
  assert.equal(Math.min(...cells.map((c) => c[1])), -1);
  assert.notDeepEqual(pennant(0), pennant(1));
});

test('text from a plan never reaches the page as HTML', () => {
  assert.doesNotMatch(readFileSync(new URL('../src/bullpen/static/team.js', import.meta.url), 'utf8'), /innerHTML|outerHTML|insertAdjacentHTML/);
});
